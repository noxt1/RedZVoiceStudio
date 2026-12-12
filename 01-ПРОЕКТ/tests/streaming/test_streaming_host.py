"""Product host integration: streaming sessions drive the existing emitters."""

from __future__ import annotations

import os
import sys
import threading
import time
import types
import unittest

import numpy as np

TESTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT = os.path.dirname(TESTS)
for _path in (PROJECT, os.path.join(PROJECT, "tools")):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import streaming_host  # noqa: E402


class FakeGate:
    PRIO_OUT = 0
    PRIO_IN = 1

    def __init__(self):
        self._lock = threading.RLock()

    def hold(self, priority, cancel=None):
        gate = self

        class _Hold:
            def __enter__(self):
                self.acquired = gate._lock.acquire(timeout=5)
                return self

            def __exit__(self, *exc):
                if self.acquired:
                    gate._lock.release()
                return False

        return _Hold()


class FakeEngine:
    def __init__(self, *, chunks=3):
        self.engine_lock = threading.RLock()
        self.lock = FakeGate()
        self.src_lang = "ru"
        self.lang = "es"
        self.incoming_lang = "ru"
        self.tts_engine = "zonos3-mini"
        self.tts_state = "READY"
        self.tts_backend = types.SimpleNamespace(sample_rate=24000)
        self.dropped = 0
        self.cancelled = 0
        self.chunks = chunks
        self.out_audio: list[np.ndarray] = []
        self.in_audio: list[np.ndarray] = []
        self.transcribed: list[int] = []
        self.translated: list[str] = []

    def transcribe(self, pcm_bytes, sr=16000, floor=0.0):
        self.transcribed.append(len(pcm_bytes))
        return "привет"

    def translate_text(self, text):
        self.translated.append(text)
        return "hola"

    def translate_text_to(self, text, src, dst):
        self.translated.append(text)
        return f"{text}->{dst}"

    def _tts_stream(self, text, lang, params):
        for index in range(self.chunks):
            yield np.full(240, 0.1 + index * 0.01, dtype=np.float32)

    def _emit_chunk(self, part, seq):
        self.out_audio.append(np.asarray(part))

    def _emit_incoming_chunk(self, part, seq):
        self.in_audio.append(np.asarray(part))


def _wait(events, predicate, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        for event in list(events):
            if predicate(event):
                return event
        time.sleep(0.01)
    return None


class StreamingHostTest(unittest.TestCase):
    def setUp(self):
        self.engine = FakeEngine()
        self.events: list[dict] = []
        self.logs: list[str] = []
        self.host = streaming_host.StreamingHost(
            self.engine, self.events.append, self.logs.append)

    def tearDown(self):
        self.host.stop()

    def test_outgoing_runs_asr_mt_tts_and_emits_existing_events(self):
        self.assertTrue(self.host.start())
        self.assertTrue(self.host.submit_outgoing(
            (np.ones(4800) * 1000).astype(np.int16).tobytes(), 16000, seq=7))
        done = _wait(self.events, lambda e: e.get("event") == "done")
        self.assertIsNotNone(done, self.events)
        self.assertEqual(done["seq"], 7)
        text = _wait(self.events, lambda e: e.get("event") == "text")
        self.assertIsNotNone(text)
        self.assertEqual(text["ru"], "привет")
        self.assertEqual(text["es"], "hola")
        self.assertEqual(len(self.engine.out_audio), 3)
        self.assertEqual(len(self.engine.transcribed), 1)
        self.assertIn("привет", self.engine.translated)

    def test_incoming_text_goes_to_monitor_emitter_only(self):
        self.assertTrue(self.host.start())
        self.assertTrue(self.host.submit_incoming("Привет", seq=9))
        queued = _wait(self.events, lambda e: e.get("event") == "incoming_queued")
        self.assertIsNotNone(queued)
        done = _wait(self.events, lambda e: e.get("event") == "incoming_done")
        self.assertIsNotNone(done, self.events)
        self.assertEqual(done["seq"], 9)
        self.assertEqual(len(self.engine.in_audio), 3)
        self.assertEqual(len(self.engine.out_audio), 0)
        self.assertEqual(self.engine.transcribed, [])

    def test_cancel_does_not_touch_the_other_direction(self):
        self.assertTrue(self.host.start())
        self.host.submit_incoming("Привет", seq=1)
        self.host.submit_outgoing(
            (np.ones(4800) * 1000).astype(np.int16).tobytes(), 16000, seq=2)
        time.sleep(0.01)
        self.host.cancel_outgoing(all_pending=True, reason="stopped")
        incoming = _wait(self.events, lambda e: e.get("event") == "incoming_done")
        outgoing = _wait(self.events, lambda e: e.get("event") == "done")
        self.assertIsNotNone(outgoing)
        self.assertIsNotNone(incoming, "incoming must complete after an outgoing cancel")

    def test_start_failure_falls_back_without_raising(self):
        broken = types.SimpleNamespace()  # no lock/src_lang at all
        host = streaming_host.StreamingHost(broken, self.events.append,
                                            self.logs.append)
        self.assertFalse(host.start())
        self.assertFalse(host.enabled)
        self.assertTrue(host.error)
        self.assertFalse(host.submit_incoming("x", 1))

    def test_snapshot_separates_selected_and_active_tts(self):
        self.assertTrue(self.host.start())
        snap = self.host.snapshot()
        self.assertEqual(snap["selected_tts"], "zonos3-mini")
        self.assertEqual(snap["active_tts"], "zonos3-mini")
        self.engine.tts_state = "LOADING"
        snap = self.host.snapshot()
        self.assertEqual(snap["active_tts"], "",
                         "a loading model is never shown as active")


if __name__ == "__main__":
    unittest.main()
