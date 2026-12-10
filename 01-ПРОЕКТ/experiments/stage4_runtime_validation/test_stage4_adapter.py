"""Stage 4 adapter tests (L1/L2): the real adapter against stub model pieces.

No GPU and no model weights: ``lm_factory``/``assets_factory``/``synth_fn`` are
injected, so these tests check the adapter's contract behaviour - chunk type,
sequence, cancellation, error propagation, capability honesty, conditioning
identity - without pretending to be the L3 run.

Run with the Zonos research interpreter (needs numpy/torch):
    python -m unittest discover -s experiments/stage4_runtime_validation -p "test_*.py" -t .
"""

from __future__ import annotations

import os
import sys
import threading
import time
import unittest
from types import SimpleNamespace

import numpy as np
import torch

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.abspath(os.path.join(HERE, "..", ".."))
if PROJECT not in sys.path:
    sys.path.insert(0, PROJECT)

from auraloom_stream.core.cancellation import CancelToken  # noqa: E402
from auraloom_stream.core.conditioning import ConditioningArtifact  # noqa: E402
from auraloom_stream.core.errors import (  # noqa: E402
    BackendNotReady, InvalidAudio, RequestCancelled)
from auraloom_stream.core.types import (  # noqa: E402
    AudioChunk, ReferenceInput, StreamingMode, SynthParams)

from stage4_runtime_validation.zonos3_stream_backend import (  # noqa: E402
    NATIVE_SR, Zonos3StreamBackend)


class _FakeLM:
    config = SimpleNamespace(speaker_embedding_dim=192,
                             speaker_embedding_codec="mect")


class _FakeAssets:
    def grow(self, lm):
        return lm


def _artifact(payload=None) -> ConditioningArtifact:
    return ConditioningArtifact(
        backend_id="zonos3-mini", signature=("x", 1, 1),
        payload=payload or {"embedding": torch.zeros(192)},
        size_bytes=768)


def _fake_synth(chunks: int = 3, frames: int = 441, delay: float = 0.0,
                raise_at: int | None = None):
    def synth(lm, request, *, assets, device, on_audio=None, stream=None):
        pcm_all = []
        for i in range(chunks):
            if raise_at is not None and i == raise_at:
                raise RuntimeError("injected decoder failure")
            pcm = np.full(frames, 0.1, dtype=np.float32)
            pcm_all.append(pcm)
            if on_audio is not None:
                on_audio(pcm)
            if delay:
                time.sleep(delay)
        return SimpleNamespace(pcm=np.concatenate(pcm_all))
    return synth


def _backend(mode: str = "prefix", synth=None) -> Zonos3StreamBackend:
    return Zonos3StreamBackend(
        "unused", mode=mode, device="cpu",
        lm_factory=lambda: _FakeLM(),
        assets_factory=lambda lm: _FakeAssets(),
        synth_fn=synth or _fake_synth())


class CapabilitiesTests(unittest.TestCase):
    def test_modes_declare_honest_streaming(self):
        self.assertIs(_backend("prefix").capabilities().streaming,
                      StreamingMode.INCREMENTAL)
        self.assertIs(_backend("streaming").capabilities().streaming,
                      StreamingMode.CLAUSE)
        self.assertIs(_backend("baseline").capabilities().streaming,
                      StreamingMode.ONESHOT)

    def test_optional_capabilities_are_conservative(self):
        caps = _backend("prefix").capabilities()
        self.assertFalse(caps.early_partial_decode)
        self.assertEqual(caps.suspend_resume, "none")
        self.assertEqual(caps.latent_handoff, "pcm_only")
        self.assertFalse(caps.thread_safe)
        self.assertEqual(caps.schema_version, "auraloom.caps/1")

    def test_languages(self):
        backend = _backend()
        self.assertTrue(backend.supports("ru"))
        self.assertTrue(backend.supports("es"))
        self.assertFalse(backend.supports("zz"))


class LifecycleTests(unittest.TestCase):
    def test_stream_before_load_is_not_ready(self):
        backend = _backend()
        with self.assertRaises(BackendNotReady):
            list(backend.stream("hi", "ru", SynthParams(), CancelToken()))

    def test_stream_requires_token(self):
        backend = _backend()
        with self.assertRaises(TypeError):
            list(backend.stream("hi", "ru", SynthParams(), None))

    def test_load_requires_artifact(self):
        with self.assertRaises(TypeError):
            _backend().load("not-an-artifact")

    def test_set_conditioning_before_load_is_false(self):
        self.assertFalse(_backend().set_conditioning(_artifact()))

    def test_missing_reference_is_invalid_audio_without_model_load(self):
        backend = _backend()
        with self.assertRaises(InvalidAudio):
            backend.prepare_conditioning(
                ReferenceInput(r"C:\does\not\exist.wav", ("", 0, 0)))

    def test_unsupported_language_after_load(self):
        backend = _backend()
        backend.load(_artifact())
        with self.assertRaises(Exception) as ctx:
            list(backend.stream("hi", "zz", SynthParams(), CancelToken()))
        self.assertIn("UnsupportedLanguage", type(ctx.exception).__name__)


class StreamContractTests(unittest.TestCase):
    def _loaded(self, synth=None, mode="prefix") -> Zonos3StreamBackend:
        backend = _backend(mode, synth)
        backend.load(_artifact())
        return backend

    def test_chunks_are_contract_audio_chunks(self):
        chunks = list(self._loaded().stream("Привет", "ru", SynthParams(),
                                           CancelToken()))
        self.assertEqual(len(chunks), 3)
        self.assertTrue(all(isinstance(c, AudioChunk) for c in chunks))
        self.assertEqual([c.seq for c in chunks], [0, 1, 2])
        self.assertEqual({c.sample_rate for c in chunks}, {NATIVE_SR})
        self.assertTrue(all(c.pcm.dtype == np.float32 for c in chunks))

    def test_no_chunk_after_cancel(self):
        token = CancelToken()
        delivered = []
        with self.assertRaises(RequestCancelled):
            for chunk in self._loaded(_fake_synth(chunks=50, delay=0.01)).stream(
                    "Привет", "ru", SynthParams(), token):
                delivered.append(chunk)
                if len(delivered) == 1:
                    token.cancel("stopped")
        self.assertLessEqual(len(delivered), 2)
        time.sleep(0.1)
        self.assertLess(threading.active_count(), 10)

    def test_decoder_error_propagates(self):
        backend = self._loaded(_fake_synth(raise_at=1))
        with self.assertRaises(RuntimeError):
            list(backend.stream("Привет", "ru", SynthParams(), CancelToken()))

    def test_backend_usable_after_error(self):
        backend = self._loaded(_fake_synth(raise_at=1))
        with self.assertRaises(RuntimeError):
            list(backend.stream("Привет", "ru", SynthParams(), CancelToken()))
        backend.load(_artifact())
        backend._synth_fn = _fake_synth()
        chunks = list(backend.stream("Привет", "ru", SynthParams(), CancelToken()))
        self.assertEqual(len(chunks), 3)

    def test_full_synth_concatenates_stream(self):
        backend = self._loaded()
        pcm = backend.synth("Привет", "ru", SynthParams(), CancelToken())
        self.assertEqual(pcm.size, 3 * 441)

    def test_baseline_emits_one_chunk(self):
        backend = self._loaded(mode="baseline")
        chunks = list(backend.stream("Привет", "ru", SynthParams(), CancelToken()))
        self.assertEqual(len(chunks), 1)

    def test_streaming_mode_slices_at_half_second(self):
        backend = self._loaded(_fake_synth(chunks=1, frames=NATIVE_SR),
                               mode="streaming")
        chunks = list(backend.stream("Привет", "ru", SynthParams(), CancelToken()))
        self.assertEqual(len(chunks), 2)
        self.assertEqual(chunks[0].frames, NATIVE_SR // 2)


if __name__ == "__main__":
    unittest.main()
