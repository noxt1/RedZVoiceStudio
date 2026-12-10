"""Stage 4 adapter: real ZONOS3-Mini behind the Wave 2 ``TTSBackend`` (I-01).

This is an *integration* adapter, not a second backend API: it implements the
frozen contract from ``auraloom_stream.core.backend`` and uses the upstream
ZONOS3-Mini reference runtime (``zonos3.reference``) as the model. It never
imports the app and it never defines its own chunk, token or capability type.

Three technically available modes (all through ``TTSBackend.stream``):

* ``"prefix"``   - true row-driven prefix decode: the codec streams audio while
  the LM is still generating (``on_audio`` of ``zonos3.reference.synth``).
  Declares ``INCREMENTAL``.
* ``"streaming"`` - whole-clause generation, then the PCM is sliced into 0.5 s
  chunks (the installed HF-port behaviour). Declares ``CLAUSE``.
* ``"baseline"`` - whole-clause generation, one chunk. Declares ``ONESHOT``.

The mode is a constructor parameter, so every mode declares its capability
honestly and a benchmark can compare them with identical input.

Conditioning: for this checkpoint the voice identity prepared from the
reference clip is a speaker embedding (192-d, MECT encoder). It is derived
from the reference audio only - never from the text - so it is cached under a
key without ``text_hash`` (see ``STAGE4_CONDITIONING_CACHE_VALIDATION.md``).
The reference-codes path of upstream imports ``fcntl`` and is not usable on
Windows; that is recorded, not hidden.
"""

from __future__ import annotations

import base64
import io
import json
import os
import queue
import threading
import time
from dataclasses import dataclass, field
from typing import Iterator

import numpy as np
import torch

from auraloom_stream.core.backend import BackendCapabilities, BackendStats
from auraloom_stream.core.cancellation import CancelToken
from auraloom_stream.core.conditioning import ConditioningArtifact, new_artifact
from auraloom_stream.core.errors import (
    BackendNotReady,
    InvalidAudio,
    RequestCancelled,
    UnsupportedLanguage,
)
from auraloom_stream.core.types import (
    AudioChunk,
    ReferenceInput,
    StreamingMode,
    SynthParams,
    sanitize_pcm,
)

#: Product language code -> upstream ZONOS3 server language code.
LANG_CODES: dict[str, str] = {
    "ru": "ru", "es": "es", "en": "en_us", "it": "it", "fr": "fr_fr",
    "de": "de", "pt": "pt_br", "ja": "ja", "ko": "ko", "cmn": "cmn", "ar": "ar",
}
SUPPORTED_LANGS = tuple(LANG_CODES)

#: The upstream codec's native output rate (zonos3.generation.SAMPLE_RATE).
NATIVE_SR = 44_100
#: Version of the conditioning payload this adapter produces.
CONDITIONING_SCHEMA = "zonos3.speaker/1"
#: 0.5 s slice used by the installed-port-compatible "streaming" mode.
PORT_SLICE_S = 0.5


class _GenerationCancelled(Exception):
    """Internal: raised from the audio callback to stop the LM loop."""


@dataclass
class _Counters:
    requests: int = 0
    chunks: int = 0
    audio_frames: int = 0
    cancelled: int = 0
    errors: int = 0
    first_chunk_ms: int = 0
    last_synth_ms: int = 0


class Zonos3StreamBackend:
    """``auraloom_stream`` I-01 implementation over real ZONOS3-Mini."""

    backend_id = "zonos3-mini"
    model_id = "Zyphra/ZONOS3-Mini"
    model_revision = "2921b8821772b0bd10a04456863d21abf9d2f283"
    artifact_id = "zonos3-speaker"
    artifact_version = CONDITIONING_SCHEMA
    params_digest = ""

    def __init__(self, lm_root: str, *, mode: str = "prefix",
                 device: str | None = None, dtype: str = "bf16",
                 max_reference_seconds: float = 10.0,
                 queue_max_chunks: int = 64,
                 stream_settings: dict | None = None,
                 synth_fn=None, assets_factory=None, lm_factory=None) -> None:
        if mode not in ("prefix", "streaming", "baseline"):
            raise ValueError(f"unknown mode {mode!r}")
        self.mode = mode
        self._lm_root = str(lm_root)
        self._device = torch.device(
            device or ("cuda" if torch.cuda.is_available() else "cpu"))
        self._dtype = torch.bfloat16 if dtype == "bf16" else torch.float32
        self._max_ref_s = float(max_reference_seconds)
        self._queue_max = int(queue_max_chunks)
        self._stream_settings = dict(stream_settings or {})
        # Injectables keep the L1 tests model-free; the L3 run uses the real ones.
        self._synth_fn = synth_fn
        self._assets_factory = assets_factory
        self._lm_factory = lm_factory
        self._lm = None
        self._assets = None
        self._cond: ConditioningArtifact | None = None
        self._loaded = False
        self._lock = threading.RLock()
        self._counters = _Counters()
        self.load_ms = 0
        self.unload_ms = 0
        self.warmup_ms = 0
        self._load_started = 0.0

    # ------------------------------------------------------------------ I-01
    def capabilities(self) -> BackendCapabilities:
        if self.mode == "prefix":
            return BackendCapabilities(
                streaming=StreamingMode.INCREMENTAL,
                native_sample_rate=NATIVE_SR,
                languages=SUPPORTED_LANGS,
                max_text_chars=2000,
                chunk_ms_range=(20, 700),
                hot_voice_swap=True,
                deterministic=False,   # seeded sampling, not proven bit-stable
                thread_safe=False,     # one GPU, one synthesis at a time
                cancel_granularity="chunk",
                finish_flush=True,
                metrics_marks=("T3", "T4", "T5", "T6"),
                suspend_resume="none",
                early_partial_decode=False,  # policy gate (D-25) not passed
                latent_handoff="pcm_only",
                conditioning_lifecycle="cached",
                hold_back_ramp_ms=0,
                first_chunk_policy="immediate",
            )
        return BackendCapabilities(
            streaming=(StreamingMode.CLAUSE if self.mode == "streaming"
                       else StreamingMode.ONESHOT),
            native_sample_rate=NATIVE_SR,
            languages=SUPPORTED_LANGS,
            max_text_chars=2000,
            chunk_ms_range=(500, 500) if self.mode == "streaming" else (0, 0),
            hot_voice_swap=True,
            deterministic=False,
            thread_safe=False,
            cancel_granularity="chunk",
            finish_flush=False,
            metrics_marks=("T3", "T4", "T5", "T6"),
            suspend_resume="none",
            early_partial_decode=False,
            latent_handoff="pcm_only",
            conditioning_lifecycle="cached",
            hold_back_ramp_ms=0,
            first_chunk_policy="immediate",
        )

    def supports(self, lang: str) -> bool:
        return str(lang or "").lower() in SUPPORTED_LANGS

    def prepare_conditioning(self, ref: ReferenceInput,
                             token: CancelToken | None = None
                             ) -> ConditioningArtifact:
        self._check_token(token)
        if not ref.path or not os.path.isfile(ref.path):
            raise InvalidAudio(
                "reference file is missing",
                details={"schema": CONDITIONING_SCHEMA})
        self._ensure_model()
        import soundfile as sf
        wav, sr = sf.read(ref.path, dtype="float32", always_2d=True)
        if wav.size == 0:
            raise InvalidAudio("reference file is empty")
        max_frames = int(self._max_ref_s * sr)
        wav = wav[:max_frames]
        seconds = wav.shape[0] / float(sr)
        pcm_t = torch.from_numpy(np.ascontiguousarray(wav.T))
        c = self._lm.config
        encoder = self._assets.speaker_encoder(
            c.speaker_embedding_codec, c.speaker_embedding_dim, self._device)
        self._check_token(token)
        with torch.inference_mode():
            output = encoder(pcm_t, int(sr))
        candidates = output if isinstance(output, tuple) else (output,)
        embedding = None
        for candidate in candidates:
            candidate = candidate.squeeze(0).to(dtype=torch.float32, device="cpu")
            if candidate.numel() == c.speaker_embedding_dim:
                embedding = candidate.reshape(-1).contiguous()
                break
        if embedding is None:
            raise InvalidAudio(
                f"speaker encoder did not produce {c.speaker_embedding_dim}-d "
                "embedding")
        payload = {"embedding": embedding, "schema": CONDITIONING_SCHEMA,
                   "encoder": str(c.speaker_embedding_codec)}
        return new_artifact(
            self.backend_id, ref, payload, reference_seconds=seconds,
            release_fn=lambda: payload.pop("embedding", None),
            size_bytes=int(embedding.numel() * embedding.element_size()))

    def load(self, cond: ConditioningArtifact, device: str = "cuda") -> None:
        if not isinstance(cond, ConditioningArtifact):
            raise TypeError("load() expects a ConditioningArtifact (I-01)")
        if cond.backend_id != self.backend_id:
            raise ValueError(
                f"conditioning belongs to {cond.backend_id!r}, not {self.backend_id!r}")
        with self._lock:
            self._ensure_model()
            self._cond = cond
            self._loaded = True

    def set_conditioning(self, cond: ConditioningArtifact) -> bool:
        if not isinstance(cond, ConditioningArtifact):
            return False
        if cond.backend_id != self.backend_id:
            return False
        with self._lock:
            if self._lm is None:
                return False
            self._cond = cond
            return True

    def warmup(self, lang: str, token: CancelToken | None = None) -> bool:
        if not self._loaded:
            return False
        t0 = time.perf_counter()
        produced = 0
        try:
            for chunk in self.stream("Прогрев голоса.", lang,
                                     SynthParams.from_dict({"max_tokens": 16}),
                                     token or CancelToken()):
                produced += chunk.frames
                if produced > 0:
                    break
        except Exception:  # noqa: BLE001 - warmup reports False, never kills
            return False
        finally:
            self.warmup_ms = int((time.perf_counter() - t0) * 1000)
        return produced > 0

    def stream(self, text: str, lang: str, params: SynthParams,
               token: CancelToken) -> Iterator[AudioChunk]:
        if token is None:
            raise TypeError("stream() requires a CancelToken (I-01)")
        with self._lock:
            if not self._loaded or self._lm is None:
                raise BackendNotReady("zonos3-mini is not loaded")
            if self._cond is None:
                raise BackendNotReady("no conditioning is set")
            if not self.supports(lang):
                raise UnsupportedLanguage(
                    f"language {lang!r} is not declared",
                    details={"declared": len(SUPPORTED_LANGS)})
            cond = self._cond
        self._check_token(token)
        request = self._build_request(text, lang, params, cond)
        streaming = self.mode == "prefix"
        settings = self._make_stream_settings()
        chunk_q: "queue.Queue[tuple]" = queue.Queue(maxsize=self._queue_max)
        stop = threading.Event()
        t_start = time.perf_counter()

        def on_audio(pcm: np.ndarray) -> None:
            if token.is_set():
                raise _GenerationCancelled()
            if stop.is_set():
                return
            while not stop.is_set():
                try:
                    chunk_q.put(("chunk", time.perf_counter(), pcm), timeout=0.02)
                    return
                except queue.Full:
                    continue

        def run() -> None:
            try:
                synth = self._synth_fn
                if synth is None:
                    from zonos3.reference.synth import synthesize as synth
                result = synth(
                    self._lm, request, assets=self._assets,
                    device=self._device,
                    on_audio=on_audio if streaming else None,
                    stream=settings)
                if not streaming:
                    pcm = np.asarray(result.pcm, dtype=np.float32).reshape(-1)
                    if self.mode == "streaming":
                        step = int(PORT_SLICE_S * NATIVE_SR)
                        for i in range(0, max(len(pcm), 1), step):
                            on_audio(pcm[i:i + step])
                    else:
                        on_audio(pcm)
                chunk_q.put(("done", time.perf_counter(), result))
            except _GenerationCancelled:
                chunk_q.put(("cancelled", time.perf_counter(), None))
            except BaseException as exc:  # noqa: BLE001 - forwarded to consumer
                chunk_q.put(("error", time.perf_counter(), exc))

        worker = threading.Thread(target=run, name="zonos3-stream",
                                  daemon=True)
        worker.start()
        seq = 0
        first = True
        emitted_frames = 0
        try:
            while True:
                kind, ts, payload = chunk_q.get()
                if kind == "chunk":
                    if token.is_set():
                        raise RequestCancelled(token.reason or "cancelled")
                    pcm = sanitize_pcm(payload)
                    if pcm.size == 0:
                        continue
                    if first:
                        self._counters.first_chunk_ms = int(
                            (ts - t_start) * 1000)
                        first = False
                    emitted_frames += pcm.size
                    self._counters.chunks += 1
                    yield AudioChunk(pcm=pcm, sample_rate=NATIVE_SR, seq=seq,
                                     seam=False, final=False,
                                     synth_ms=int((ts - t_start) * 1000))
                    seq += 1
                elif kind == "done":
                    self._counters.requests += 1
                    self._counters.audio_frames += emitted_frames
                    self._counters.last_synth_ms = int(
                        (ts - t_start) * 1000)
                    return
                elif kind == "cancelled":
                    self._counters.cancelled += 1
                    raise RequestCancelled(token.reason or "cancelled")
                else:
                    self._counters.errors += 1
                    raise payload
        finally:
            stop.set()
            worker.join(timeout=2.0)

    def synth(self, text: str, lang: str, params: SynthParams,
              token: CancelToken) -> np.ndarray:
        parts = [c.pcm for c in self.stream(text, lang, params, token)]
        if not parts:
            return np.zeros(0, dtype=np.float32)
        return np.concatenate(parts).astype(np.float32, copy=False)

    def stats(self) -> BackendStats:
        extra = {"mode": self.mode, "model_revision": self.model_revision,
                 "requests": self._counters.requests,
                 "chunks": self._counters.chunks,
                 "cancelled": self._counters.cancelled,
                 "errors": self._counters.errors}
        vram = alloc = 0.0
        if torch.cuda.is_available():
            vram = torch.cuda.memory_reserved() / 2**20
            alloc = torch.cuda.memory_allocated() / 2**20
        return BackendStats(
            engine=self.backend_id, loaded=bool(self._loaded),
            load_ms=int(self.load_ms), unload_ms=int(self.unload_ms),
            warmup_ms=int(self.warmup_ms),
            last_synth_ms=int(self._counters.last_synth_ms),
            first_chunk_ms=int(self._counters.first_chunk_ms),
            audio_seconds=round(self._counters.audio_frames / NATIVE_SR, 2),
            vram_mb=round(vram, 1), vram_allocated_mb=round(alloc, 1),
            reference_seconds=(float(self._cond.reference_seconds)
                               if self._cond else 0.0),
            has_reference_text=False, streaming=self.mode == "prefix",
            extra=extra)

    def unload(self) -> None:
        t0 = time.perf_counter()
        with self._lock:
            self._cond = None
            self._loaded = False
            self._lm = None
            self._assets = None
        import gc
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
            torch.cuda.ipc_collect()
        self.unload_ms = int((time.perf_counter() - t0) * 1000)

    # ------------------------------------------------------------- internals
    def _check_token(self, token: CancelToken | None) -> None:
        if token is not None and token.is_set():
            raise RequestCancelled(token.reason or "cancelled")

    def _ensure_model(self) -> None:
        if self._lm is not None:
            return
        t0 = time.perf_counter()
        lm_factory = self._lm_factory
        if lm_factory is None:
            from zonos3.reference.lm import Zonos3LM
            lm_factory = lambda: Zonos3LM.load(  # noqa: E731
                self._lm_root, device=self._device, dtype=self._dtype)
        assets_factory = self._assets_factory
        if assets_factory is None:
            from zonos3.reference.synth import ReferenceAssets
            assets_factory = lambda lm: ReferenceAssets.load()  # noqa: E731
        lm = lm_factory()
        assets = assets_factory(lm)
        if hasattr(assets, "grow"):
            assets.grow(lm)
        self._lm, self._assets = lm, assets
        self.load_ms = int((time.perf_counter() - t0) * 1000)

    def _build_request(self, text: str, lang: str, params: SynthParams,
                       cond: ConditioningArtifact) -> dict:
        embedding = cond.payload.get("embedding")
        if embedding is None:
            raise BackendNotReady("conditioning payload was released")
        buf = io.BytesIO()
        np.save(buf, embedding.detach().cpu().numpy())
        request = {
            "text": str(text),
            "language": LANG_CODES[str(lang).lower()],
            "speaker_embedding_base64": base64.b64encode(
                buf.getvalue()).decode("ascii"),
            "speaker_mode": "embedding",
        }
        values = params.to_dict() if params else {}
        for key in ("seed", "temperature", "top_p", "top_k", "min_p",
                    "max_tokens", "fade_out_ms"):
            value = values.get(key)
            if value is None:
                continue
            request[{"top_k": "topk"}.get(key, key)] = value
        if self.mode != "prefix":
            request["stream_decode"] = "whole"
        return request

    def _make_stream_settings(self):
        from zonos3.tts.stream import StreamSettings
        known = {k: v for k, v in self._stream_settings.items()
                 if k in ("chunk", "first_chunk", "hold_back", "context")}
        return StreamSettings(**known)
