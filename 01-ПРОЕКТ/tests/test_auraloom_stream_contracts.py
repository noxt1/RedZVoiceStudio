"""L1 contract tests for ``auraloom_stream`` (Stage 3, Wave 1 Stream B).

These tests prove the *contracts*, not a production engine: value types,
capability planning, cancellation semantics, buffer math, ACK ordering,
lifecycle FSM and privacy lint. Everything here is pure logic with a fake
clock - no audio device, no model, no GPU (test level L1, I-05).

Run: ``python -m unittest tests.test_auraloom_stream_contracts -v``
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _path in (ROOT, os.path.join(ROOT, "tools"), os.path.join(ROOT, "app")):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from auraloom_stream.core import (  # noqa: E402
    backend, buffer, cancellation, conditioning, errors, lifecycle, metrics,
    playback, scheduler, transport, types)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _chunk(n: int = 240, rate: int = 24000, seq: int = 0, **kw) -> types.AudioChunk:
    return types.AudioChunk(pcm=np.zeros(n, dtype=np.float32),
                            sample_rate=rate, seq=seq, **kw)


def _ack(request_id="out-1", epoch=1, sink="cable_out", seq=1,
         kind="registered", frames=0, rate=24000, ts=1.0) -> dict:
    return {"cmd": "ack", "request_id": request_id, "epoch": epoch,
            "sink_id": sink, "seq": seq, "kind": kind, "frames": frames,
            "sample_rate": rate, "timestamp": ts}


class FakeBackend:
    """Minimal structural backend for the runtime protocol check."""

    backend_id = "fake"

    def capabilities(self):
        return backend.BackendCapabilities(
            streaming=types.StreamingMode.INCREMENTAL,
            native_sample_rate=24000, languages=("ru", "es"))

    def prepare_conditioning(self, ref, token=None):
        return conditioning.new_artifact("fake", ref, payload=np.zeros(4))

    def load(self, cond, device="cuda"):
        pass

    def set_conditioning(self, cond):
        return True

    def warmup(self, lang, token=None):
        return True

    def stream(self, text, lang, params, token):
        yield _chunk()

    def synth(self, text, lang, params, token):
        return np.zeros(240, dtype=np.float32)

    def supports(self, lang):
        return lang in ("ru", "es")

    def stats(self):
        return backend.BackendStats(engine="fake")

    def unload(self):
        pass


# ---------------------------------------------------------------------------
# M-01 types
# ---------------------------------------------------------------------------


class SinkAndIdTests(unittest.TestCase):
    def test_sink_values_are_the_existing_ledger_names(self):
        # Absorption: no new sink names next to the SinkLedger ones.
        self.assertEqual(types.Sink.CABLE.value, "cable_out")
        self.assertEqual(types.Sink.MONITOR.value, "monitor_out")
        self.assertEqual(types.Sink.PLAYBACK.value, "playback_out")
        self.assertEqual(types.Sink.INCOMING.value, "incoming_out")

    def test_routing_roles(self):
        self.assertIs(types.SINK_ROLE[types.Sink.CABLE],
                      types.RequestRole.OUTGOING)
        self.assertIs(types.SINK_ROLE[types.Sink.INCOMING],
                      types.RequestRole.INCOMING)

    def test_request_ids_keep_existing_format(self):
        self.assertEqual(types.make_request_id("outgoing", 7), "out-7")
        self.assertEqual(types.make_request_id("incoming", 3), "in-3")
        self.assertEqual(types.make_request_id("replay", 1), "rep-1")
        self.assertEqual(types.make_request_id("unknown", 5), "req-5")

    def test_stream_request_requires_identity_and_lang(self):
        with self.assertRaises(ValueError):
            types.StreamRequest(request_id="", text="x", lang="ru",
                                sink=types.Sink.CABLE)
        with self.assertRaises(ValueError):
            types.StreamRequest(request_id="r1", text="x", lang="",
                                sink=types.Sink.CABLE)
        req = types.StreamRequest(request_id="r1", text="hola", lang="es",
                                  sink=types.Sink.CABLE)
        self.assertIs(req.role, types.RequestRole.OUTGOING)

    def test_priority_order_is_the_gate_order(self):
        self.assertLess(types.Priority.LIVE_OUT, types.Priority.LIVE_IN)
        self.assertLess(types.Priority.LIVE_IN, types.Priority.REPLAY)


class SynthParamsTests(unittest.TestCase):
    def test_digest_is_insertion_order_independent(self):
        a = types.SynthParams.from_dict({"temperature": 0.7, "speed": 0.9})
        b = types.SynthParams.from_dict({"speed": 0.9, "temperature": 0.7})
        self.assertEqual(a, b)
        self.assertEqual(a.digest(), b.digest())

    def test_digest_changes_with_value(self):
        a = types.SynthParams.from_dict({"temperature": 0.7})
        b = types.SynthParams.from_dict({"temperature": 0.8})
        self.assertNotEqual(a.digest(), b.digest())

    def test_frozen_and_nested_values_are_hashable(self):
        p = types.SynthParams.from_dict({"weights": [1, 2], "nested": {"b": 1}})
        hash(p)  # must not raise
        with self.assertRaises(Exception):
            p.values = ()  # frozen

    def test_empty_params_are_falsy(self):
        self.assertFalse(types.EMPTY_PARAMS)
        self.assertFalse(types.SynthParams.from_dict({}))
        self.assertTrue(types.SynthParams.from_dict({"a": 1}))


class AudioChunkTests(unittest.TestCase):
    def test_valid_chunk_metadata(self):
        c = _chunk(2400, 24000)
        self.assertEqual(c.frames, 2400)
        self.assertAlmostEqual(c.duration_ms, 100.0)

    def test_rejects_wrong_dtype_shape_and_rate(self):
        with self.assertRaises(errors.InvalidAudio):
            types.AudioChunk(pcm=np.zeros(4, dtype=np.float64),
                             sample_rate=24000)
        with self.assertRaises(errors.InvalidAudio):
            types.AudioChunk(pcm=np.zeros((2, 2), dtype=np.float32),
                             sample_rate=24000)
        with self.assertRaises(errors.InvalidAudio):
            types.AudioChunk(pcm=np.zeros(4, dtype=np.float32),
                             sample_rate=0)
        with self.assertRaises(errors.InvalidAudio):
            types.AudioChunk(pcm=np.zeros(4, dtype=np.float32),
                             sample_rate=24000, seq=-1)

    def test_sanitize_pcm_repairs_only_at_ingress(self):
        raw = np.array([[np.nan, 2.0], [np.inf, -3.0]], dtype=np.float64)
        out = types.sanitize_pcm(raw)
        self.assertEqual(out.dtype, np.float32)
        self.assertEqual(out.ndim, 1)
        self.assertTrue(np.all(np.isfinite(out)))
        self.assertLessEqual(float(np.abs(out).max()), 1.0)
        self.assertTrue(out.flags["C_CONTIGUOUS"])


class ReferenceTests(unittest.TestCase):
    def test_signature_tracks_file_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "reference.wav")
            with open(path, "wb") as fh:
                fh.write(b"1234")
            sig1 = types.reference_signature(path)
            self.assertEqual(sig1[1], 4)
            self.assertEqual(sig1[0], os.path.abspath(path))
            with open(path, "ab") as fh:
                fh.write(b"56")
            sig2 = types.reference_signature(path)
            self.assertNotEqual(sig1, sig2)
            ref = types.ReferenceInput.from_path(path)
            self.assertEqual(ref.signature, sig2)

    def test_missing_reference_is_not_an_exception(self):
        self.assertEqual(types.reference_signature("Z:/nope/none.wav"),
                         ("", 0, 0))


# ---------------------------------------------------------------------------
# I-01 backend
# ---------------------------------------------------------------------------


class BackendContractTests(unittest.TestCase):
    def test_capabilities_validation_and_query(self):
        caps = backend.BackendCapabilities(
            streaming=types.StreamingMode.CLAUSE, native_sample_rate=24000,
            languages=("ru", "es"), chunk_ms_range=(40, 500))
        self.assertTrue(caps.supports("ES"))
        self.assertFalse(caps.supports("de"))
        self.assertFalse(caps.is_incremental)
        self.assertEqual(caps.as_record()["languages"], 2)
        with self.assertRaises(ValueError):
            backend.BackendCapabilities(streaming=types.StreamingMode.CLAUSE,
                                        native_sample_rate=0,
                                        languages=("ru",))
        with self.assertRaises(ValueError):
            backend.BackendCapabilities(streaming=types.StreamingMode.CLAUSE,
                                        native_sample_rate=24000,
                                        languages=("ru",),
                                        chunk_ms_range=(500, 40))

    def test_plan_text_incremental_is_one_request(self):
        caps = backend.BackendCapabilities(
            streaming=types.StreamingMode.INCREMENTAL,
            native_sample_rate=24000, languages=("ru",))
        self.assertEqual(backend.plan_text(caps, "раз, два. три"),
                         ("раз, два. три",))

    def test_plan_text_clause_splits_and_wraps(self):
        caps = backend.BackendCapabilities(
            streaming=types.StreamingMode.CLAUSE,
            native_sample_rate=24000, languages=("es",))
        plan = backend.plan_text(caps, "Hola amigo, ¿qué tal? Nos vemos.",
                                 max_clause_words=3)
        self.assertGreater(len(plan), 1)
        self.assertTrue(all(len(c.split()) <= 3 for c in plan))
        self.assertEqual(" ".join(plan).replace("  ", " "),
                         "Hola amigo, ¿qué tal? Nos vemos.")

    def test_plan_text_oneshot_still_slices(self):
        caps = backend.BackendCapabilities(
            streaming=types.StreamingMode.ONESHOT,
            native_sample_rate=24000, languages=("ru",))
        self.assertEqual(backend.plan_text(caps, "первое. второе"),
                         ("первое.", "второе"))
        self.assertEqual(backend.plan_text(caps, "   "), ())

    def test_existing_class_shape_satisfies_protocol(self):
        self.assertIsInstance(FakeBackend(), backend.TTSBackend)

    def test_registry(self):
        reg = backend.DictBackendRegistry()
        reg.register("fake", FakeBackend)
        self.assertEqual(reg.ids(), ["fake"])
        self.assertIsInstance(reg.create("fake"), FakeBackend)
        with self.assertRaises(KeyError):
            reg.create("missing")
        with self.assertRaises(ValueError):
            reg.register("", FakeBackend)


# ---------------------------------------------------------------------------
# M-03 conditioning
# ---------------------------------------------------------------------------


class ConditioningTests(unittest.TestCase):
    def _ref(self, path="C:/v/ref.wav", text=None):
        return types.ReferenceInput(path=path, signature=(path, 10, 100),
                                    text=text)

    def test_cache_key_components(self):
        base = conditioning.cache_key("zonos", self._ref())
        self.assertEqual(base, conditioning.cache_key("zonos", self._ref()))
        self.assertNotEqual(base, conditioning.cache_key("qwen", self._ref()))
        moved = types.ReferenceInput(path="C:/v/ref.wav",
                                     signature=("C:/v/ref.wav", 10, 101))
        self.assertNotEqual(base, conditioning.cache_key("zonos", moved))
        with_text = conditioning.cache_key("zonos", self._ref(text="hola"))
        self.assertNotEqual(base, with_text)
        self.assertNotEqual(
            base, conditioning.cache_key("zonos", self._ref(), "voice-b"))

    def test_artifact_release_is_idempotent(self):
        calls = []
        ref = self._ref()
        art = conditioning.new_artifact("zonos", ref, payload=np.zeros(8),
                                        release_fn=lambda: calls.append(1))
        self.assertGreater(art.size_bytes, 0)
        self.assertFalse(art.released)
        art.release()
        art.release()
        self.assertEqual(calls, [1])
        self.assertTrue(art.released)
        self.assertIsNone(art.payload)

    def test_artifact_matches_signature(self):
        ref = self._ref()
        art = conditioning.new_artifact("zonos", ref, payload=object())
        self.assertTrue(art.matches("zonos", ref))
        self.assertFalse(art.matches("qwen", ref))

    def test_cache_stats(self):
        stats = conditioning.CacheStats(hits=3, misses=1, entries=2)
        self.assertAlmostEqual(stats.hit_rate, 0.75)
        self.assertEqual(stats.as_dict()["entries"], 2)

    def test_artifact_bytes_understands_nested_payloads(self):
        payload = (np.zeros(10, dtype=np.float32),
                   {"x": np.zeros(5, dtype=np.float32)})
        self.assertEqual(conditioning.artifact_bytes(payload), 60)


# ---------------------------------------------------------------------------
# M-08 cancellation
# ---------------------------------------------------------------------------


class CancellationTests(unittest.TestCase):
    def test_first_reason_wins_and_is_idempotent(self):
        token = cancellation.CancelToken()
        self.assertFalse(token.is_set())
        self.assertTrue(token.cancel(cancellation.CancelReason.STOPPED))
        self.assertFalse(token.cancel(cancellation.CancelReason.SHUTDOWN))
        self.assertEqual(token.reason, cancellation.CancelReason.STOPPED)
        self.assertTrue(token.is_set())
        self.assertTrue(token.wait(0))

    def test_raise_if_cancelled_is_not_an_engine_error(self):
        token = cancellation.CancelToken()
        token.cancel(cancellation.CancelReason.MODEL_SWITCHED)
        with self.assertRaises(errors.RequestCancelled) as ctx:
            token.raise_if_cancelled()
        self.assertEqual(ctx.exception.reason_code, "model_switched")

    def test_manager_hierarchy_session_cancels_requests(self):
        mgr = cancellation.CancellationManager()
        session = mgr.new_session()
        a = mgr.new_request("out-1", sink="cable_out")
        b = mgr.new_request("in-1", sink="incoming_out")
        self.assertEqual(mgr.live(), 2)
        mgr.cancel_all(cancellation.CancelReason.MODEL_SWITCHED)
        self.assertTrue(session.is_set())
        self.assertTrue(a.is_set())
        self.assertTrue(b.is_set())
        # A request born after the session died starts cancelled.
        c = mgr.new_request("out-2")
        self.assertTrue(c.is_set())

    def test_cancel_sink_targets_only_that_sink(self):
        mgr = cancellation.CancellationManager()
        mgr.new_session()
        cable = mgr.new_request("out-1", sink="cable_out")
        incoming = mgr.new_request("in-1", sink="incoming_out")
        self.assertEqual(mgr.cancel_sink("cable_out",
                                         cancellation.CancelReason.STOPPED), 1)
        self.assertTrue(cable.is_set())
        self.assertFalse(incoming.is_set())

    def test_finish_removes_registry_but_token_stays_valid(self):
        mgr = cancellation.CancellationManager()
        mgr.new_session()
        token = mgr.new_request("out-1", sink="cable_out")
        mgr.finish_request("out-1")
        self.assertEqual(mgr.live(), 0)
        self.assertIsNone(mgr.token("out-1"))
        self.assertFalse(mgr.cancel("out-1"))
        self.assertEqual(mgr.stats["stale"], 1)
        token.cancel()  # the holder can still cancel its own token
        self.assertTrue(token.is_set())

    def test_manager_snapshot_is_privacy_safe(self):
        mgr = cancellation.CancellationManager()
        mgr.new_session()
        mgr.new_request("out-1", sink="cable_out")
        snap = mgr.snapshot()
        self.assertEqual(snap["live"], 1)
        self.assertIn("counters", snap)


# ---------------------------------------------------------------------------
# M-05 buffer math
# ---------------------------------------------------------------------------


class BufferMathTests(unittest.TestCase):
    def test_frame_math_roundtrip(self):
        self.assertAlmostEqual(types.frames_to_ms(48000, 48000), 1000.0)
        self.assertEqual(types.ms_to_frames(1000.0, 48000), 48000)
        self.assertEqual(types.ms_to_frames(types.frames_to_ms(240, 24000),
                                            24000), 240)

    def test_capacity_is_time_based(self):
        limits = buffer.BufferLimits(max_seconds=30.0)
        self.assertEqual(buffer.capacity_frames(limits, 48000), 1_440_000)
        # float32 mono: 4 bytes per frame -> 5.76 MB (spec MR-08).
        self.assertEqual(buffer.capacity_bytes(limits, 48000), 5_760_000)
        self.assertEqual(buffer.capacity_frames(limits, 24000), 720_000)

    def test_limits_validation_and_watermarks(self):
        limits = buffer.BufferLimits()
        self.assertLess(buffer.low_watermark_frames(limits, 48000),
                        buffer.high_watermark_frames(limits, 48000))
        with self.assertRaises(ValueError):
            buffer.BufferLimits(max_items=0)
        with self.assertRaises(ValueError):
            buffer.BufferLimits(high_watermark=0.4, low_watermark=0.6)

    def test_pre_roll_and_pressure(self):
        limits = buffer.BufferLimits(start_threshold_ms=150)
        self.assertFalse(buffer.start_ready(149.0, limits))
        self.assertTrue(buffer.start_ready(150.0, limits))
        self.assertTrue(buffer.start_ready(0.0, limits, request_ended=True))
        self.assertAlmostEqual(buffer.pressure(48000, limits, 48000),
                               1.0 / 30.0)

    def test_overflow_math(self):
        limits = buffer.BufferLimits(max_seconds=1.0)
        self.assertFalse(buffer.should_drop_oldest(400, 400, limits, 1000))
        self.assertTrue(buffer.should_drop_oldest(900, 200, limits, 1000))

    def test_buffer_state_fsm(self):
        limits = buffer.BufferLimits(start_threshold_ms=150,
                                     low_watermark_ms=250)
        self.assertIs(buffer.buffer_state(0, limits, 1000, active=False),
                      buffer.BufferState.EMPTY)
        self.assertIs(buffer.buffer_state(100, limits, 1000, active=True),
                      buffer.BufferState.PREROLL)
        self.assertIs(buffer.buffer_state(200, limits, 1000, active=True),
                      buffer.BufferState.LOW)
        self.assertIs(buffer.buffer_state(400, limits, 1000, active=True),
                      buffer.BufferState.HEALTHY)
        self.assertIs(buffer.buffer_state(100, limits, 1000, active=True,
                                          ended=True),
                      buffer.BufferState.DRAINING)


# ---------------------------------------------------------------------------
# M-06 playback ownership
# ---------------------------------------------------------------------------


class PlaybackTests(unittest.TestCase):
    def test_rate_candidates_order_and_dedupe(self):
        rates = playback.rate_candidates(preferred=48000,
                                         device_default=44100,
                                         source_rate=24000)
        self.assertEqual(rates[0], 48000)
        self.assertEqual(rates[1], 24000)
        self.assertEqual(rates[2], 44100)
        self.assertEqual(len(rates), len(set(rates)))

    def test_one_owner_per_sink(self):
        owners = playback.SinkOwnerRegistry()
        owners.claim(types.Sink.CABLE, "MicBridge")
        with self.assertRaises(errors.PlaybackOwnerConflict):
            owners.claim(types.Sink.CABLE, "LiveEngine")
        # Idempotent for the same owner.
        owners.claim(types.Sink.CABLE, "MicBridge")
        self.assertEqual(owners.owner(types.Sink.CABLE), "MicBridge")
        self.assertFalse(owners.release(types.Sink.CABLE, "other"))
        self.assertTrue(owners.release(types.Sink.CABLE, "MicBridge"))
        owners.claim(types.Sink.CABLE, "LiveEngine")
        self.assertEqual(owners.snapshot(), {"cable_out": "LiveEngine"})

    def test_config_validation(self):
        with self.assertRaises(ValueError):
            playback.PlaybackConfig(sink=types.Sink.CABLE, block_frames=0)
        with self.assertRaises(ValueError):
            playback.PlaybackConfig(sink=types.Sink.CABLE, gain=-1.0)
        cfg = playback.PlaybackConfig(sink=types.Sink.MONITOR)
        self.assertEqual(cfg.crossfade_ms, 10)


# ---------------------------------------------------------------------------
# M-04 scheduler
# ---------------------------------------------------------------------------


class SchedulerTests(unittest.TestCase):
    def test_request_transitions(self):
        self.assertTrue(scheduler.can_transition(
            scheduler.RequestState.QUEUED, scheduler.RequestState.CONDITIONING))
        self.assertTrue(scheduler.can_transition(
            scheduler.RequestState.SYNTHESIZING,
            scheduler.RequestState.PARTIAL_FAILED))
        self.assertFalse(scheduler.can_transition(
            scheduler.RequestState.DONE, scheduler.RequestState.PLAYING))
        self.assertTrue(scheduler.is_terminal(scheduler.RequestState.DONE))
        self.assertTrue(scheduler.is_terminal(
            scheduler.RequestState.CANCELLED))
        self.assertFalse(scheduler.is_terminal(
            scheduler.RequestState.PLAYING))

    def test_every_terminal_state_has_one_outcome(self):
        for state in scheduler.TERMINAL_REQUEST_STATES:
            self.assertIn(state, scheduler.OUTCOME_OF_STATE)
        self.assertEqual(len(set(scheduler.OUTCOME_OF_STATE.values())),
                         len(scheduler.OUTCOME_OF_STATE))

    def test_merge_only_same_sink_lang_voice(self):
        a = types.StreamRequest(request_id="r1", text="hola", lang="ru",
                                sink=types.Sink.INCOMING)
        b = types.StreamRequest(request_id="r2", text="amigo", lang="ru",
                                sink=types.Sink.INCOMING)
        self.assertEqual(scheduler.merge_texts(a, b), "hola amigo")
        other_lang = types.StreamRequest(request_id="r3", text="x", lang="es",
                                         sink=types.Sink.INCOMING)
        self.assertIsNone(scheduler.merge_texts(a, other_lang))
        other_sink = types.StreamRequest(request_id="r4", text="x", lang="ru",
                                         sink=types.Sink.CABLE)
        self.assertIsNone(scheduler.merge_texts(a, other_sink))
        other_voice = types.StreamRequest(request_id="r5", text="x", lang="ru",
                                          sink=types.Sink.INCOMING,
                                          voice_profile="v2")
        self.assertIsNone(scheduler.merge_texts(a, other_voice))

    def test_select_next_priority_then_arrival(self):
        low = types.StreamRequest(request_id="in-1", text="a", lang="ru",
                                  sink=types.Sink.INCOMING,
                                  priority=types.Priority.LIVE_IN,
                                  created_ts=1.0)
        high = types.StreamRequest(request_id="out-1", text="b", lang="es",
                                   sink=types.Sink.CABLE,
                                   priority=types.Priority.LIVE_OUT,
                                   created_ts=2.0)
        self.assertIs(scheduler.select_next([low, high]), high)
        older = types.StreamRequest(request_id="out-2", text="c", lang="es",
                                    sink=types.Sink.CABLE,
                                    priority=types.Priority.LIVE_OUT,
                                    created_ts=0.5)
        self.assertIs(scheduler.select_next([low, high, older]), older)
        self.assertIsNone(scheduler.select_next(
            [low], supported={"in-1": False}))
        self.assertIs(scheduler.select_next(
            [low], ready={"in-1": False}), None)

    def test_credit_window(self):
        window = scheduler.CreditWindow(max_lookahead_ms=1000,
                                        ack_interval_ms=200,
                                        ack_audio_ms=500,
                                        ack_timeout_s=3.0)
        self.assertTrue(window.has_credit(0, 0, 24000))
        self.assertFalse(window.has_credit(24000, 0, 24000))  # 1000 ms == cap
        self.assertTrue(window.has_credit(24000, 12000, 24000))  # 500 ms
        self.assertTrue(window.ack_due(1.0, 0.7))
        self.assertFalse(window.ack_due(1.0, 0.9))
        self.assertTrue(window.ack_due(1.0, 0.9, last_ack_audio_ms=600))
        self.assertTrue(window.stalled(4.1, 1.0))
        self.assertFalse(window.stalled(3.9, 1.0))


# ---------------------------------------------------------------------------
# M-07 metrics
# ---------------------------------------------------------------------------


class MetricsTests(unittest.TestCase):
    def _record(self) -> metrics.RequestMetrics:
        rec = metrics.RequestMetrics(request_id="out-1")
        for stage, ts in ((metrics.Stage.T0, 10.0), (metrics.Stage.T2, 10.1),
                          (metrics.Stage.T3, 10.4), (metrics.Stage.T4, 10.5),
                          (metrics.Stage.T5, 10.6), (metrics.Stage.T6, 10.7),
                          (metrics.Stage.T8, 11.0)):
            self.assertTrue(rec.mark(stage, ts))
        return rec

    def test_marks_are_write_once(self):
        rec = self._record()
        self.assertFalse(rec.mark(metrics.Stage.T3, 99.0))
        self.assertEqual(rec.ts(metrics.Stage.T3), 10.4)
        self.assertEqual(rec.violations, 1)

    def test_order_check(self):
        rec = self._record()
        self.assertTrue(rec.ordered())
        rec.marks[int(metrics.Stage.T5)] = 1.0  # regress on purpose
        self.assertFalse(rec.ordered())

    def test_derive_never_conflates_ttfa_t6_t7(self):
        rec = self._record()
        derived = rec.derive()
        self.assertEqual(derived["ttfa_ms"], 300)          # T3-T2
        self.assertEqual(derived["first_chunk_ms"], 400)    # T4-T2
        self.assertIsNone(derived["route_ms"])              # no T7 -> None
        self.assertIsNone(derived["playback_start_ms"])     # T7 is required
        self.assertEqual(derived["generation_ms"], 900)     # T8-T2
        # T6 exists but is never reported as T7/end-to-end.
        self.assertEqual(derived["device_delay_ms"],
                         int(round((10.7 - 10.6) * 1000)))

    def test_legacy_phrase_timing_fields_are_preserved(self):
        rec = self._record()
        rec.mark(metrics.Stage.T9, 12.0)
        derived = rec.derive()
        for legacy in ("wait_ms", "first_ms", "tts_ms", "total_ms"):
            self.assertIn(legacy, derived)

    def test_record_privacy_lint(self):
        rec = self._record()
        ok, reason = metrics.lint_record(rec.as_record())
        self.assertTrue(ok, reason)
        self.assertFalse(metrics.lint_record({"text": "hello"})[0])
        self.assertFalse(metrics.lint_record({"pcm": np.zeros(1)})[0])
        self.assertFalse(metrics.lint_record({"op_id": "x" * 100})[0])
        self.assertFalse(metrics.lint_record({"data": [1, 2]})[0])
        self.assertTrue(metrics.lint_record(
            {"request_id": "out-1", "played_ms": 1.5, "ok": True})[0])


# ---------------------------------------------------------------------------
# M-09 lifecycle
# ---------------------------------------------------------------------------


class LifecycleTests(unittest.TestCase):
    def test_transition_table(self):
        self.assertTrue(lifecycle.can_transition(
            lifecycle.LifecycleState.READY, lifecycle.LifecycleState.SWITCHING))
        self.assertTrue(lifecycle.can_transition(
            lifecycle.LifecycleState.WARMING, lifecycle.LifecycleState.READY))
        self.assertTrue(lifecycle.can_transition(
            lifecycle.LifecycleState.MODEL_MISSING,
            lifecycle.LifecycleState.LOADING))
        self.assertFalse(lifecycle.can_transition(
            lifecycle.LifecycleState.UNLOADED, lifecycle.LifecycleState.READY))
        self.assertFalse(lifecycle.can_transition(
            lifecycle.LifecycleState.READY, lifecycle.LifecycleState.WARMING))

    def test_attempt_generation_absorbs_tts_seq(self):
        gen = lifecycle.AttemptGeneration()
        self.assertEqual(gen.current(), 0)
        first = gen.begin()
        self.assertTrue(gen.is_current(first))
        second = gen.begin()
        self.assertFalse(gen.is_current(first))  # stale load must not win
        self.assertTrue(gen.is_current(second))

    def test_switch_transaction_order_is_frozen(self):
        steps = lifecycle.switch_steps()
        self.assertLess(steps.index("cancel_all(MODEL_SWITCHED)"),
                        steps.index("gate.acquire(OUT, token, timeout)"))
        self.assertLess(steps.index("gate.acquire(OUT, token, timeout)"),
                        steps.index("attempt = attempts.begin()"))
        self.assertLess(steps.index("warmup_new()"),
                        steps.index("if not attempts.is_current(attempt): "
                                    "discard; return"))
        self.assertLess(steps.index("if not attempts.is_current(attempt): "
                                    "discard; return"),
                        steps.index("publish(READY)"))
        self.assertLess(steps.index("publish(READY)"),
                        steps.index("gate.release()"))

    def test_switch_policy_is_bounded(self):
        policy = lifecycle.SwitchPolicy()
        self.assertGreater(policy.gate_timeout_s, 0)
        with self.assertRaises(ValueError):
            lifecycle.SwitchPolicy(gate_timeout_s=0)


# ---------------------------------------------------------------------------
# I-03 transport
# ---------------------------------------------------------------------------


class TransportAckTests(unittest.TestCase):
    def test_validate_ack(self):
        self.assertEqual(transport.validate_ack(_ack()), (True, ""))
        self.assertFalse(transport.validate_ack(_ack(kind="played"))[0])
        self.assertFalse(transport.validate_ack(_ack(kind="consumed",
                                                     frames=0))[0])
        self.assertFalse(transport.validate_ack(_ack(epoch=0))[0])
        bad = _ack()
        bad["frames"] = True  # bool is not a counter
        self.assertFalse(transport.validate_ack(bad)[0])
        bad = _ack()
        bad["timestamp"] = -1.0
        self.assertFalse(transport.validate_ack(bad)[0])
        self.assertFalse(transport.validate_ack({"cmd": "cancel"})[0])

    def test_ack_ordering_happy_path(self):
        order = transport.AckOrdering()
        self.assertTrue(order.observe(_ack(seq=1, kind="registered"))[0])
        self.assertTrue(order.observe(_ack(seq=2, kind="buffered",
                                           frames=4800))[0])
        self.assertTrue(order.observe(_ack(seq=3, kind="consumed",
                                           frames=2400))[0])
        self.assertTrue(order.observe(_ack(seq=4, kind="consumed",
                                           frames=4800))[0])
        self.assertEqual(order.consumed_frames("out-1", 1), 4800)

    def test_ack_requires_registered_barrier(self):
        order = transport.AckOrdering()
        ok, reason = order.observe(_ack(seq=1, kind="consumed", frames=10))
        self.assertFalse(ok)
        self.assertEqual(reason, "no_registered_barrier")

    def test_ack_seq_is_per_sink_and_never_reused(self):
        order = transport.AckOrdering()
        self.assertTrue(order.observe(_ack(request_id="out-1", seq=1))[0])
        self.assertFalse(order.observe(_ack(request_id="out-1", seq=1))[0])
        self.assertFalse(order.observe(_ack(request_id="out-2", seq=1))[0])
        # Another sink has its own counter.
        self.assertTrue(order.observe(_ack(request_id="in-1", sink="incoming_out",
                                           seq=1))[0])

    def test_ack_consumed_monotonic_and_epoch_stale(self):
        order = transport.AckOrdering()
        order.observe(_ack(seq=1, kind="registered"))
        order.observe(_ack(seq=2, kind="consumed", frames=100))
        self.assertFalse(order.observe(_ack(seq=3, kind="consumed",
                                            frames=100))[0])
        self.assertTrue(order.observe(_ack(seq=4, kind="consumed",
                                           frames=200))[0])
        # An event of an older epoch after a newer one is stale.
        order.observe(_ack(seq=5, kind="registered", epoch=2))
        ok, reason = order.observe(_ack(seq=6, kind="buffered", epoch=1,
                                        frames=1))
        self.assertFalse(ok)
        self.assertEqual(reason, "stale_epoch")

    def test_ack_terminal_seal_allows_one_final_consumed(self):
        order = transport.AckOrdering()
        order.observe(_ack(seq=1, kind="registered"))
        order.observe(_ack(seq=2, kind="consumed", frames=100))
        order.seal("out-1", 1)
        self.assertFalse(order.observe(_ack(seq=3, kind="buffered",
                                            frames=10))[0])
        self.assertTrue(order.observe(_ack(seq=4, kind="consumed",
                                           frames=120))[0])
        self.assertFalse(order.observe(_ack(seq=5, kind="consumed",
                                            frames=140))[0])
        # A new lifecycle under the same id needs a new registered barrier.
        ok, reason = order.observe(_ack(seq=6, kind="buffered", epoch=2,
                                        frames=1))
        self.assertFalse(ok)
        self.assertEqual(reason, "no_registered_barrier")
        self.assertTrue(order.observe(_ack(seq=7, kind="registered",
                                           epoch=2))[0])


class TransportControlTests(unittest.TestCase):
    def test_cancel_message_and_validation(self):
        msg = transport.cancel_message("out-1", "superseded")
        self.assertEqual(transport.validate_cancel(msg), (True, ""))
        self.assertFalse(transport.validate_cancel({"cmd": "cancel"})[0])
        legacy = transport.cancel_message("out-1", "stopped",
                                          legacy={"seq": 4, "job_id": "j1"})
        self.assertTrue(transport.validate_cancel(legacy)[0])
        self.assertFalse(transport.validate_cancel(
            transport.cancel_message("out-1", "nonsense"))[0])
        self.assertFalse(transport.validate_cancel(
            transport.cancel_message("out-1", "stopped", epoch=-1))[0])

    def test_flush_message_and_receipt(self):
        msg = transport.flush_message("cable_out", "stopped", epoch=3)
        self.assertEqual(transport.validate_flush(msg), (True, ""))
        self.assertFalse(transport.validate_flush({"cmd": "flush"})[0])
        receipt = transport.flush_receipt("cable_out", 4800, requests=2,
                                          epoch=3)
        self.assertEqual(transport.validate_flush_receipt(receipt), (True, ""))
        bad = dict(receipt, discarded_frames=-1)
        self.assertFalse(transport.validate_flush_receipt(bad)[0])

    def test_stream_end_is_exactly_one_terminal_event(self):
        event = transport.stream_end_event("out-1", "done", first_chunk_ms=100,
                                           synth_ms=900, audio_ms=800)
        self.assertEqual(transport.validate_stream_end(event), (True, ""))
        self.assertFalse(transport.validate_stream_end(
            transport.stream_end_event("out-1", "queued"))[0])
        self.assertFalse(transport.validate_stream_end(
            transport.stream_end_event("", "done"))[0])


class ErrorTaxonomyTests(unittest.TestCase):
    def test_records_are_privacy_bounded(self):
        exc = errors.BackendOOM("cuda oom", details={"vram_mb": 15360})
        record = exc.as_record()
        self.assertEqual(record["reason_code"], "backend_oom")
        self.assertEqual(record["vram_mb"], 15360)
        self.assertLessEqual(len(record["message"]), 300)


if __name__ == "__main__":
    unittest.main()
