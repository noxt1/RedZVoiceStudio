"""M-01 ``core.types`` - shared value types of the streaming engine.

Contract: ``Documentation/REPORTS/STREAMING_ENGINE_CONTRACTS.md`` §I-02.

This module is numpy-only and owns no state: enums, frozen request/chunk
records, synthesis parameters and chunk policy. It absorbs the primitive
shapes of:

* ``tools/tts_backends.py`` ``TtsBackend.stream`` (numpy float32 chunks at
  ``SAMPLE_RATE`` = 24 kHz);
* ``tools/live_translate.py`` request/seq identity (``out-<seq>`` /
  ``in-<seq>``, ``Engine.gen`` guards);
* ``app/audio_queue.py`` overflow classes (CAPTURED / TTS / CONTROL);
* ``app/playback_metrics.py`` sink names (``cable_out``, ``monitor_out``,
  ``playback_out``, ``incoming_out``).

No audio, text or embedding is ever copied into metrics records; see
``metrics.py``.
"""

from __future__ import annotations

import hashlib
import os
import time
from dataclasses import dataclass, field
from enum import IntEnum, StrEnum
from typing import Any, Mapping

import numpy as np

from .errors import InvalidAudio

# ---------------------------------------------------------------------------
# Sinks and roles
# ---------------------------------------------------------------------------


class Sink(StrEnum):
    """Physical playback sinks - the exact ``SinkLedger`` names.

    A *sink* is a physical output stream with one ledger and exactly one
    playback owner. The four existing hosts map 1:1:

    * ``CABLE``    - ``MicBridge._out`` (mic mix + outgoing translation).
    * ``MONITOR``  - ``MicBridge._mon`` (headphone duplicate + incoming).
    * ``PLAYBACK`` - ``LiveEngine._play_stream`` fallback outgoing.
    * ``INCOMING`` - ``LiveEngine._incoming_stream`` fallback incoming.

    Two sinks may play at the same time; synthesis is still serialized by
    the model gate (SR-10).
    """

    CABLE = "cable_out"
    MONITOR = "monitor_out"
    PLAYBACK = "playback_out"
    INCOMING = "incoming_out"


class RequestRole(StrEnum):
    """What a request feeds: outgoing translation, incoming, or replay."""

    OUTGOING = "outgoing"
    INCOMING = "incoming"
    REPLAY = "replay"


#: Routing policy (unchanged from the product): outgoing -> CABLE (+ monitor
#: duplicate when the bridge owns one), incoming -> MONITOR/INCOMING only.
#: Incoming audio must never enter the CABLE sink (echo/audio-loop guard,
#: ``MicBridge.push_incoming_pcm``).
SINK_ROLE: dict[Sink, RequestRole] = {
    Sink.CABLE: RequestRole.OUTGOING,
    Sink.MONITOR: RequestRole.INCOMING,
    Sink.PLAYBACK: RequestRole.OUTGOING,
    Sink.INCOMING: RequestRole.INCOMING,
}


class Priority(IntEnum):
    """Scheduler classes, highest first (absorbs ``_TtsGate`` priorities)."""

    LIVE_OUT = 0   # the user's own phrase (PRIO_OUT today)
    LIVE_IN = 1    # the peer's phrase in headphones (PRIO_IN today)
    REPLAY = 2     # explicit replay / soundboard


class StreamingMode(StrEnum):
    """Backend capability, never a model name (SR-01)."""

    INCREMENTAL = "incremental"   # audio during decode
    CLAUSE = "clause"             # generation per clause
    ONESHOT = "oneshot"           # one full generation, sliced afterwards


# ---------------------------------------------------------------------------
# Synthesis parameters
# ---------------------------------------------------------------------------


def _freeze(value: Any) -> Any:
    """Make a parameter value hashable and stable for the cache key."""
    if isinstance(value, dict):
        return tuple(sorted((str(k), _freeze(v)) for k, v in value.items()))
    if isinstance(value, (list, tuple)):
        return tuple(_freeze(v) for v in value)
    if isinstance(value, set):
        return tuple(sorted(_freeze(v) for v in value))
    return value


@dataclass(frozen=True)
class SynthParams:
    """Immutable synthesis parameters with a stable digest.

    Replaces the mutable ``params: dict`` passed today to
    ``TtsBackend.stream``. Immutability matters because:

    * one ``StreamRequest`` may be merged/queued while another thread reads it;
    * caches (conditioning, phrase audio) key on ``digest()`` - a mutated dict
      would silently produce stale hits;
    * metrics must record what was actually used.

    ``values`` holds sorted ``(key, value)`` pairs so equal mappings produce
    equal digests regardless of insertion order.
    """

    values: tuple[tuple[str, Any], ...] = ()

    @classmethod
    def from_dict(cls, data: Mapping[str, Any] | None) -> "SynthParams":
        items = tuple(sorted((str(k), _freeze(v))
                             for k, v in dict(data or {}).items()))
        return cls(items)

    def to_dict(self) -> dict[str, Any]:
        return {k: v for k, v in self.values}

    def get(self, key: str, default: Any = None) -> Any:
        for k, v in self.values:
            if k == key:
                return v
        return default

    def digest(self) -> str:
        """Short stable hash used by cache keys and benchmark records."""
        h = hashlib.blake2b(digest_size=8)
        for key, value in self.values:
            h.update(f"{key}={value!r};".encode("utf-8", "replace"))
        return h.hexdigest()

    def __bool__(self) -> bool:
        return bool(self.values)


EMPTY_PARAMS = SynthParams()


# ---------------------------------------------------------------------------
# Reference input (conditioning signature)
# ---------------------------------------------------------------------------


def reference_signature(path: str) -> tuple[str, int, int]:
    """``(abspath, size, mtime_ns)`` of the reference file.

    Absorbs ``tts_backends._ref_sig`` but in nanoseconds: a same-second
    rewrite of ``reference.wav`` must still invalidate the cache (CR-01).
    A missing file is ``("", 0, 0)`` - never an exception.
    """
    try:
        st = os.stat(path)
        return (os.path.abspath(path), int(st.st_size), int(st.st_mtime_ns))
    except OSError:
        return ("", 0, 0)


@dataclass(frozen=True)
class ReferenceInput:
    """Immutable description of the reference voice.

    ``reference.wav`` itself is never written or copied; the cache stores
    derived conditioning only (VC-01, CR-09).
    """

    path: str
    signature: tuple[str, int, int] = ("", 0, 0)
    text: str | None = None
    lang: str | None = None

    @classmethod
    def from_path(cls, path: str, text: str | None = None,
                  lang: str | None = None) -> "ReferenceInput":
        return cls(str(path or ""), reference_signature(path), text, lang)


# ---------------------------------------------------------------------------
# Audio chunks
# ---------------------------------------------------------------------------


def sanitize_pcm(pcm: Any, max_abs: float = 1.0) -> np.ndarray:
    """Ingress sanitizer: finite, mono, float32, contiguous, clipped.

    The buffer ingress is the only place allowed to repair a chunk
    (NaN/inf -> 0, wrong dtype -> float32, stereo -> mean, out of range ->
    clip). It is never called from the audio callback and it counts what
    it repaired through its caller's metrics (``sanitized_chunks``).
    """
    data = np.asarray(pcm)
    if data.dtype != np.float32:
        data = data.astype(np.float32)
    if data.ndim > 1:
        data = data.mean(axis=tuple(range(1, data.ndim)))
    data = np.ascontiguousarray(data.reshape(-1), dtype=np.float32)
    if data.size:
        np.nan_to_num(data, copy=False, nan=0.0, posinf=0.0, neginf=0.0)
        np.clip(data, -max_abs, max_abs, out=data)
    return data


@dataclass(frozen=True, eq=False)
class AudioChunk:
    """One immutable TTS fragment: float32 mono PCM at ``sample_rate``.

    Produced by ``TTSBackend.stream`` and consumed by
    ``AudioChunkBuffer.push``. ``seq`` is the chunk ordinal inside one
    request (0-based, strictly increasing). ``seam`` marks the first chunk
    after a clause/segment boundary (crossfade policy applies there);
    ``final`` marks the last chunk of the request - equivalent to the
    ``end_of_request`` barrier and never required for correctness.

    The PCM array is treated as read-only: producers must not mutate it
    after yield (the buffer copies on ingress when needed).
    """

    pcm: np.ndarray
    sample_rate: int
    seq: int = 0
    seam: bool = False
    final: bool = False
    synth_ms: int = 0

    def __post_init__(self) -> None:
        if not isinstance(self.pcm, np.ndarray) or self.pcm.ndim != 1:
            raise InvalidAudio("AudioChunk.pcm must be a 1-D numpy array")
        if self.pcm.dtype != np.float32:
            raise InvalidAudio("AudioChunk.pcm must be float32")
        try:
            rate = int(self.sample_rate)
            seq = int(self.seq)
        except (TypeError, ValueError) as exc:
            raise InvalidAudio("AudioChunk metadata is not numeric") from exc
        if rate <= 0:
            raise InvalidAudio("AudioChunk.sample_rate must be > 0")
        if seq < 0:
            raise InvalidAudio("AudioChunk.seq must be >= 0")

    @property
    def frames(self) -> int:
        return int(self.pcm.size)

    @property
    def duration_ms(self) -> float:
        return frames_to_ms(self.frames, self.sample_rate)


# ---------------------------------------------------------------------------
# Requests
# ---------------------------------------------------------------------------


def make_request_id(role: RequestRole | str, seq: int) -> str:
    """Keep the existing ids: ``out-<seq>`` / ``in-<seq>`` (D-16).

    The id is opaque to every consumer; the engine echoes it unchanged in
    ``stream_start`` / ``chunk`` / ``stream_end`` and the GUI reuses it for
    ledger records. Replay keeps its own prefix so it never collides with
    live ids.
    """
    prefix = {"outgoing": "out", "incoming": "in",
              "replay": "rep"}.get(str(role), "req")
    return f"{prefix}-{int(seq)}"


@dataclass(frozen=True)
class StreamRequest:
    """A unit of synthesis work (one phrase, one sink, one priority).

    Absorbs the payload of the existing ``translate`` / ``speak`` /
    ``incoming_speak`` IPC commands plus the scheduler metadata they lack.
    ``request_id`` is the same id used by ``SinkLedger`` records, so
    synthesis, playback and ACK speak about one identity.
    """

    request_id: str
    text: str
    lang: str
    sink: Sink
    priority: Priority = Priority.LIVE_OUT
    params: SynthParams = field(default_factory=lambda: EMPTY_PARAMS)
    seq: int = 0
    op_id: str = ""
    created_ts: float = 0.0
    voice_profile: str | None = None

    def __post_init__(self) -> None:
        if not self.request_id:
            raise ValueError("StreamRequest.request_id is required")
        if not self.lang:
            raise ValueError("StreamRequest.lang is required")

    @property
    def role(self) -> RequestRole:
        return SINK_ROLE[self.sink]

    def age_ms(self, now: float | None = None) -> float:
        if not self.created_ts:
            return 0.0
        return max(0.0, ((now if now is not None else time.monotonic())
                         - self.created_ts) * 1000.0)


# ---------------------------------------------------------------------------
# Policy
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ChunkPolicy:
    """Chunk and buffering policy - parameters, not constants (SR-04).

    Defaults mirror the current product tuning (Stage 1 adaptive pre-roll,
    ``_split_tts_chunks`` max 8 words) and the Streaming Engine design:

    * ``max_clause_words`` - clause planner bound for CLAUSE/ONESHOT;
    * ``start_threshold_ms`` - pre-roll before opening playback (150 ms was
      the measured adaptive value: 167 ms / 0 underruns vs 33 ms / 24);
    * ``low_watermark_ms`` - scheduler keeps pulling below this;
    * ``max_chunk_ms`` - ingress split bound for the device callback;
    * ``max_lookahead_ms`` - unplayed audio per request before the producer
      suspends (SR-06);
    * ACK cadence: every ``ack_interval_ms`` or ``ack_audio_ms`` of audio,
      and ``ack_timeout_s`` without ACK pauses pulling (marks a metric).
    """

    max_clause_words: int = 8
    start_threshold_ms: int = 150
    low_watermark_ms: int = 250
    target_buffer_ms: int = 500
    max_chunk_ms: int = 40
    max_lookahead_ms: int = 1500
    ack_interval_ms: int = 200
    ack_audio_ms: int = 500
    ack_timeout_s: float = 3.0

    def __post_init__(self) -> None:
        if self.max_lookahead_ms <= 0 or self.max_clause_words <= 0:
            raise ValueError("ChunkPolicy bounds must be positive")
        if not (0 <= self.start_threshold_ms <= self.target_buffer_ms):
            raise ValueError("start_threshold_ms must be <= target_buffer_ms")


#: Mode presets from the existing product modes (fast/balanced/quality).
MODE_POLICIES: dict[str, ChunkPolicy] = {
    "fast": ChunkPolicy(max_clause_words=6, start_threshold_ms=100,
                        low_watermark_ms=200, target_buffer_ms=300),
    "balanced": ChunkPolicy(),
    "quality": ChunkPolicy(max_clause_words=10, start_threshold_ms=250,
                           low_watermark_ms=350, target_buffer_ms=800),
}


# ---------------------------------------------------------------------------
# Frame/time math (single source for every component)
# ---------------------------------------------------------------------------


def frames_to_ms(frames: int, sample_rate: int) -> float:
    if not sample_rate or sample_rate <= 0:
        return 0.0
    return float(frames) * 1000.0 / float(sample_rate)


def ms_to_frames(ms: float, sample_rate: int) -> int:
    if not sample_rate or sample_rate <= 0:
        return 0
    return int(round(float(ms) * float(sample_rate) / 1000.0))


__all__ = [
    "Sink", "RequestRole", "SINK_ROLE", "Priority", "StreamingMode",
    "SynthParams", "EMPTY_PARAMS", "ReferenceInput", "reference_signature",
    "AudioChunk", "sanitize_pcm", "make_request_id", "StreamRequest",
    "ChunkPolicy", "MODE_POLICIES", "frames_to_ms", "ms_to_frames",
]
