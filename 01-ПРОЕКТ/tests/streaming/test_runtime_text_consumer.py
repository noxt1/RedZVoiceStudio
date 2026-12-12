"""Runtime extension: text-originated sessions and product-owned playback.

The product already owns audio playback. When a chunk consumer is supplied,
the streaming core must hand chunks to it instead of creating a second audio
owner; text-originated requests (incoming translation) skip ASR/MT but use the
same session, queue, cancellation and telemetry.
"""

from __future__ import annotations

import os
import sys
import unittest

import numpy as np

TESTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT = os.path.dirname(TESTS)
for _path in (PROJECT,):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from auraloom_stream.core.adapters import AdapterSet, AsrResult  # noqa: E402
from auraloom_stream.core.errors import InvalidAudio  # noqa: E402
from auraloom_stream.core.runtime import (  # noqa: E402
    EngineConfig, StreamingEngineCore,
)
from auraloom_stream.core.session import Direction, Segment  # noqa: E402
from auraloom_stream.core.types import AudioChunk  # noqa: E402


class RecordingAsr:
    def __init__(self):
        self.calls = 0

    def transcribe(self, pcm, sample_rate, language, partial, token):
        self.calls += 1
        token.raise_if_cancelled()
        return AsrResult(text="hola", lang=language or "es")


class RecordingMt:
    def __init__(self):
        self.calls = 0

    def translate(self, text, src, dst, context, token):
        self.calls += 1
        token.raise_if_cancelled()
        return f"{text}->{dst}"


class ChunkingTts:
    def __init__(self, chunks=3):
        self.calls = 0
        self.chunks = chunks

    def stream(self, text, lang, params, token):
        self.calls += 1
        for index in range(self.chunks):
            token.raise_if_cancelled()
            yield AudioChunk(
                pcm=np.full(240, 0.05, dtype=np.float32), sample_rate=24000,
                seq=index, seam=index == 0, final=index == self.chunks - 1,
                synth_ms=1)


def _core(asr=None, mt=None, tts=None):
    received = []
    finished = []

    def consumer(direction, request_id, chunk, token):
        received.append((direction.value, request_id, int(chunk.frames)))
        return True

    def observer(direction, request_id, outcome, reason):
        finished.append((direction.value, request_id, outcome, reason))

    adapters = AdapterSet(asr=asr or RecordingAsr(), mt=mt or RecordingMt(),
                          tts=tts or ChunkingTts())
    core = StreamingEngineCore(adapters, EngineConfig(), chunk_consumer=consumer,
                               request_observer=observer)
    return core, received, finished


class TextSessionTest(unittest.TestCase):
    def test_text_request_skips_asr_and_mt_and_reaches_tts(self):
        asr, mt, tts = RecordingAsr(), RecordingMt(), ChunkingTts()
        core, received, finished = _core(asr, mt, tts)
        self.assertIsNotNone(core.submit_text(Direction.INCOMING, "Привет"))
        self.assertTrue(core.process_one(Direction.INCOMING))
        self.assertEqual(asr.calls, 0, "text must not be sent to ASR")
        self.assertEqual(mt.calls, 0, "text must not be sent to MT")
        self.assertEqual(tts.calls, 1)
        self.assertEqual(len(received), 3)
        self.assertTrue(all(direction == "incoming"
                            for direction, _rid, _frames in received))
        self.assertEqual(finished[0][2], "done")

    def test_audio_request_still_uses_asr_mt_tts(self):
        asr, mt, tts = RecordingAsr(), RecordingMt(), ChunkingTts()
        core, received, finished = _core(asr, mt, tts)
        pcm = np.full(4800, 0.1, dtype=np.float32)
        core.submit(Direction.OUTGOING, pcm, 48000)
        self.assertTrue(core.process_one(Direction.OUTGOING))
        self.assertEqual((asr.calls, mt.calls, tts.calls), (1, 1, 1))
        self.assertEqual(len(received), 3)
        self.assertEqual(finished[0][0], "outgoing")

    def test_product_playback_owner_is_reported(self):
        core, _received, _finished = _core()
        snapshot = core.snapshot()
        self.assertEqual(snapshot["playback_owner"], "product")

    def test_empty_text_is_rejected_and_segment_needs_audio_or_text(self):
        core, _received, _finished = _core()
        self.assertIsNone(core.submit_text(Direction.INCOMING, "   "))
        with self.assertRaises(InvalidAudio):
            Segment(pcm=np.zeros(0, dtype=np.float32), sample_rate=48000,
                    seq=1)

    def test_metrics_stay_privacy_linted(self):
        core, _received, _finished = _core()
        core.submit_text(Direction.INCOMING, "секретная фраза")
        core.process_one(Direction.INCOMING)
        snapshot = core.metrics.snapshot()
        self.assertEqual(snapshot["privacy_violations"], 0)
        self.assertNotIn("секретная", str(snapshot))


if __name__ == "__main__":
    unittest.main()
