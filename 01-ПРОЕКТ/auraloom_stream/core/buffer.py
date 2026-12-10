"""M-05 ``core.buffer`` - AudioChunkBuffer contract (one per sink).

Contract: ``Documentation/REPORTS/STREAMING_ENGINE_CONTRACTS.md`` §M-05.

Absorbs the four playback queues that exist today:

* ``MicBridge._stream_q/_stream_len`` (cable, cap 30 s, drop-oldest)
* ``MicBridge._mon_q/_mon_len`` (monitor, cap 30 s, drop-oldest)
* ``LiveEngine._play_queue`` (fallback outgoing, 60 s / 4096 items / 120 s age)
* ``LiveEngine._incoming_q`` (fallback incoming, same limits, resampled)

and the bounded-queue mechanics of ``app/audio_queue.BoundedPcmQueue``.
The buffer is the single owner of *queued, not yet played* audio for a
sink; ``SinkLedger`` remains the single owner of *played* accounting and
is fed from the same read path (``read()`` returns spans; the callback
calls ``ledger.note_take``).

Hard invariants:

* Multi-producer ingress, serialized by the buffer's own short lock (the
  cable buffer is fed by the scheduler, the monitor buffer by outgoing
  duplicate and incoming paths - exactly the existing ``MicBridge._lock``
  discipline); single consumer (device callback). ``read()`` never blocks,
  never allocates unboundedly, never does I/O or resampling; it copies at
  most ``frames`` samples and returns spans.
* ``played_ms`` grows only in ``read()`` (device callback). ``push``,
  ``drop``, ``cancel``, ``clear`` and ``rescale`` never increase it.
* Entries are ``(request_id, sample_offset, pcm)``; ``sample_offset`` is
  global per request, so cancellation can discard exactly
  ``offset >= played`` and a chunk in flight after a cancel is rejected by
  offset, never appended.
* Overflow policy per class, mirroring ``audio_queue``:
  CAPTURED -> drop oldest, counted and returned; TTS -> the producer waits
  outside the callback, timeout is an explicit failure for that request;
  CONTROL -> never waits, immediate reject.
* The cap is expressed in time *and* elements *and* age; at 30 s float32
  mono 48 kHz one sink holds 1 440 000 frames = 5 760 000 bytes.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

import numpy as np

from .types import AudioChunk, Sink, frames_to_ms, ms_to_frames


class BufferState(StrEnum):
    """Buffer lifecycle FSM (see contracts §state machines)."""

    EMPTY = "empty"        # nothing queued, playback may be closed
    PREROLL = "preroll"    # queued < start_threshold; do not start yet
    HEALTHY = "healthy"    # above low watermark
    LOW = "low"            # below low watermark: scheduler keeps pulling
    UNDERRUN = "underrun"  # read starved while a request was active
    DRAINING = "draining"  # no more chunks will come; play the tail
    CLOSED = "closed"      # owner stopped; no push accepted


class OverflowPolicy(StrEnum):
    """Data classes of the audio path (absorb ``audio_queue`` constants)."""

    CAPTURED = "captured"  # mic/loopback capture: never blocks, drop oldest
    TTS = "tts"            # synthesized audio: wait outside the callback
    CONTROL = "control"    # commands: never wait, reject immediately


class PushReason(StrEnum):
    OK = "ok"
    OVERFLOW_DROPPED = "overflow_dropped"
    BACKPRESSURE_TIMEOUT = "backpressure_timeout"
    CANCELLED = "cancelled"
    STALE = "stale"
    FULL = "full"
    TOO_LARGE = "too_large"
    CLOSED = "closed"


@dataclass(frozen=True)
class PushOutcome:
    """Result of one push; ``dropped`` must be recorded in the ledger."""

    accepted: bool
    reason: PushReason = PushReason.OK
    dropped: tuple[tuple[str, int], ...] = ()
    waited_ms: float = 0.0


@dataclass(frozen=True)
class BufferLimits:
    """Bounds in time, elements and age - never elements only (R-06/D-32)."""

    max_seconds: float = 30.0
    max_items: int = 4096
    max_age_sec: float = 120.0
    start_threshold_ms: int = 150
    low_watermark_ms: int = 250
    high_watermark: float = 0.75
    low_watermark: float = 0.50

    def __post_init__(self) -> None:
        if self.max_seconds <= 0 or self.max_items <= 0:
            raise ValueError("buffer bounds must be positive")
        if not (0 < self.low_watermark <= self.high_watermark <= 1.0):
            raise ValueError("watermarks must satisfy 0 < low <= high <= 1")
        if self.start_threshold_ms < 0 or self.low_watermark_ms < 0:
            raise ValueError("thresholds must be >= 0")


@dataclass(frozen=True)
class ReadResult:
    """One device callback read. ``spans`` preserves per-request attribution."""

    frames: int
    silence_frames: int
    underrun: bool
    spans: tuple[tuple[str, int], ...] = ()
    state: BufferState = BufferState.EMPTY

    @property
    def filled(self) -> bool:
        return self.silence_frames == 0


class AudioChunkBuffer(Protocol):
    """Per-sink queue owned by one playback owner."""

    sink: Sink

    def push(self, chunk: AudioChunk, request_id: str, *,
             policy: OverflowPolicy = OverflowPolicy.TTS,
             wait_sec: float = 0.0, token=None) -> PushOutcome:
        """Enqueue a chunk. Never called from the audio callback.

        Rejects ``STALE`` when the request was cancelled/flushed or the
        chunk offset is below the request's discard floor.
        """
        ...

    def end_of_request(self, request_id: str) -> None:
        """Producer barrier: no more chunks for this request will arrive."""
        ...

    def cancel_request(self, request_id: str, reason: str = "") -> int:
        """Discard unplayed frames of one request; returns discarded frames.

        Played frames are untouched; a later in-flight chunk of the same
        request is rejected by offset, not appended.
        """
        ...

    def read(self, frames: int, out: np.ndarray) -> ReadResult:
        """Device callback only: non-blocking, bounded, no I/O."""
        ...

    def clear(self, request_id: str | None = None) -> int:
        """Discard queued audio (all or one request); returns frames."""
        ...

    def pending_ms(self) -> float:
        ...

    def played_ms(self) -> int:
        ...

    def underruns(self) -> int:
        ...

    def state(self) -> BufferState:
        ...

    def snapshot(self) -> dict:
        """Numbers only - safe for diagnostics."""
        ...


# ---------------------------------------------------------------------------
# Pure math shared by buffer, playback and scheduler
# ---------------------------------------------------------------------------


def capacity_frames(limits: BufferLimits, sample_rate: int) -> int:
    """Frame capacity at a given sink rate (time bound wins)."""
    return max(1, ms_to_frames(limits.max_seconds * 1000.0, sample_rate))


def capacity_bytes(limits: BufferLimits, sample_rate: int) -> int:
    """float32 mono: 4 bytes per frame."""
    return capacity_frames(limits, sample_rate) * 4


def high_watermark_frames(limits: BufferLimits, sample_rate: int) -> int:
    return int(capacity_frames(limits, sample_rate) * limits.high_watermark)


def low_watermark_frames(limits: BufferLimits, sample_rate: int) -> int:
    return int(capacity_frames(limits, sample_rate) * limits.low_watermark)


def start_ready(pending_ms: float, limits: BufferLimits,
                request_ended: bool = False) -> bool:
    """Pre-roll rule: start at the threshold, or early when the request ended."""
    return request_ended or pending_ms >= float(limits.start_threshold_ms)


def pressure(pending_frames: int, limits: BufferLimits,
             sample_rate: int) -> float:
    cap = capacity_frames(limits, sample_rate)
    return min(1.0, float(pending_frames) / float(cap)) if cap else 0.0


def should_drop_oldest(pending_frames: int, incoming: int,
                      limits: BufferLimits, sample_rate: int) -> bool:
    """CAPTURED policy: would the incoming chunk overflow the time bound?"""
    return pending_frames + int(incoming) > capacity_frames(limits,
                                                            sample_rate)


def buffer_state(pending_frames: int, limits: BufferLimits, sample_rate: int,
                 active: bool, ended: bool = False,
                 starving: bool = False) -> BufferState:
    """Derive the FSM state from counters (pure; used by tests and snapshot)."""
    if pending_frames <= 0:
        if ended or not active:
            return BufferState.EMPTY
        return BufferState.UNDERRUN if starving else BufferState.EMPTY
    pending_ms = frames_to_ms(pending_frames, sample_rate)
    if ended and pending_frames <= capacity_frames(limits, sample_rate):
        if pending_ms < limits.low_watermark_ms:
            return BufferState.DRAINING
    if pending_ms < limits.start_threshold_ms:
        return BufferState.PREROLL
    if pending_ms < limits.low_watermark_ms:
        return BufferState.LOW
    return BufferState.HEALTHY


__all__ = [
    "BufferState", "OverflowPolicy", "PushReason", "PushOutcome",
    "BufferLimits", "ReadResult", "AudioChunkBuffer", "capacity_frames",
    "capacity_bytes", "high_watermark_frames", "low_watermark_frames",
    "start_ready", "pressure", "should_drop_oldest", "buffer_state",
]
