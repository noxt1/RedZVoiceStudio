"""Session layer of the Auraloom Streaming Engine (prototype).

The contract package (``auraloom_stream.core``) froze the component
interfaces. This module adds the missing *session* primitive that the
product needs: one independently owned pipeline per direction
(``outgoing`` RU->ES and ``incoming`` ES->RU), with its own id, queue,
state, segment sequence, cancellation, context and audio destinations.

Why a session and not one global engine generation:

* the current engine has one ``Engine.gen`` epoch for everything - a
  language/voice switch in one direction invalidates the other direction;
* the incoming queue (``_incoming_jobs``) and the outgoing queue share one
  TTS worker, so a 6 s incoming synthesis blocks the owner's own phrase;
* incoming audio must never enter the CABLE sink while the owner's Russian
  microphone must never enter it during active translation - routing is a
  property of the direction, not of a global flag.

The module is numpy-only and imports no model code: the GUI host can import
it without ``torch``; adapters (ASR/MT/TTS) are injected protocols and live
in the engine host.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import dataclass
from enum import StrEnum

import numpy as np

from .cancellation import CancelReason, CancellationManager
from .errors import InvalidAudio
from .types import Sink

# ---------------------------------------------------------------------------
# Direction
# ---------------------------------------------------------------------------


class Direction(StrEnum):
    """The two independent product directions."""

    OUTGOING = "outgoing"
    INCOMING = "incoming"

    @property
    def capture_source(self) -> str:
        """Where the audio comes from: the owner's mic or the game loopback."""
        return "microphone" if self is Direction.OUTGOING else "loopback"

    @property
    def allowed_sinks(self) -> tuple[Sink, ...]:
        """Sinks this direction may write to.

        Outgoing: the game cable (and its monitor duplicate / fallback).
        Incoming: headphones only - never the cable, or the peer's
        translation would be sent back to the peer (audio loop).
        """
        if self is Direction.OUTGOING:
            return (Sink.CABLE, Sink.MONITOR, Sink.PLAYBACK)
        return (Sink.MONITOR, Sink.INCOMING)

    def can_reach(self, sink: Sink) -> bool:
        return sink in self.allowed_sinks


class SessionState(StrEnum):
    IDLE = "idle"
    RUNNING = "running"
    CANCELLED = "cancelled"
    FAILED = "failed"
    CLOSED = "closed"


# ---------------------------------------------------------------------------
# Segments
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Segment:
    """One captured piece of audio submitted to one session.

    ``pcm`` is mono float32 in [-1, 1] at ``sample_rate``; the capture layer
    converts int16 once. ``seq`` is the session-local segment number
    (independent per direction). ``partial`` segments are display-only
    candidates: they may be dropped under pressure, finals may not be
    silently dropped (rejection is explicit and counted).
    """

    pcm: np.ndarray
    sample_rate: int
    seq: int
    partial: bool = False
    final: bool = True
    op_id: str = ""
    captured_ts: float = 0.0
    phrase: int | None = None
    #: Text-originated request (e.g. incoming translation already in Russian):
    #: ASR and MT are skipped and the text goes straight to TTS. Empty for a
    #: captured-audio segment.
    text: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.pcm, np.ndarray) or self.pcm.ndim != 1:
            raise InvalidAudio("Segment.pcm must be a 1-D numpy array")
        if self.pcm.dtype != np.float32:
            raise InvalidAudio("Segment.pcm must be float32")
        if int(self.sample_rate) <= 0:
            raise InvalidAudio("Segment.sample_rate must be > 0")
        if int(self.seq) < 0:
            raise InvalidAudio("Segment.seq must be >= 0")
        if not self.text and self.pcm.size == 0:
            raise InvalidAudio("Segment needs pcm audio or text")

    @property
    def is_text(self) -> bool:
        return bool(self.text.strip())

    @property
    def frames(self) -> int:
        return int(self.pcm.size)

    @property
    def duration_ms(self) -> float:
        return 1000.0 * self.frames / float(self.sample_rate)


# ---------------------------------------------------------------------------
# Session ids
# ---------------------------------------------------------------------------


class SessionIds:
    """Monotonic ids with an independent counter per direction.

    A shared counter would make the incoming id depend on how many outgoing
    phrases happened before it - the ids would no longer be independent and
    a cancelled direction would skip numbers of the other. ``out-1`` and
    ``in-1`` are the first ids of each direction.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._counters: dict[Direction, int] = {d: 0 for d in Direction}

    def next(self, direction: Direction) -> str:
        prefix = "out" if direction is Direction.OUTGOING else "in"
        with self._lock:
            self._counters[direction] += 1
            return f"{prefix}-{self._counters[direction]}"

    def snapshot(self) -> dict[str, int]:
        with self._lock:
            return {d.value: n for d, n in self._counters.items()}


# ---------------------------------------------------------------------------
# Stats
# ---------------------------------------------------------------------------


@dataclass
class SessionStats:
    """Numbers only - no text, no audio (safe for diagnostics)."""

    submitted: int = 0
    accepted: int = 0
    rejected_full: int = 0
    dropped_partials: int = 0
    processed: int = 0
    completed: int = 0
    empty_asr: int = 0
    echo_skipped: int = 0
    mt_empty: int = 0
    errors: int = 0
    cancelled: int = 0
    tts_chunks: int = 0
    audio_frames: int = 0
    asr_ms_last: int = 0
    mt_ms_last: int = 0
    tts_ms_last: int = 0
    latency_ms_last: int = 0
    latency_ms_max: int = 0
    queue_wait_ms_last: int = 0
    max_queue: int = 0

    def as_dict(self) -> dict:
        return {name: int(value) for name, value in self.__dict__.items()}


# ---------------------------------------------------------------------------
# Session
# ---------------------------------------------------------------------------


class StreamSession:
    """One independently owned direction pipeline.

    Owns its queue, state, segment counter, cancellation manager, bounded
    MT context and telemetry. Two sessions never share a lock, a token or a
    queue - that is the property the prototype tests prove.
    """

    def __init__(self, direction: Direction, session_id: str, *,
                 source_lang: str, target_lang: str,
                 queue_capacity: int = 8, context_size: int = 4,
                 clock=time.monotonic) -> None:
        self.direction = Direction(direction)
        self.session_id = str(session_id)
        self.source_lang = str(source_lang or "")
        self.target_lang = str(target_lang or "")
        self.queue_capacity = max(1, int(queue_capacity))
        self.context_size = max(0, int(context_size))
        self.sinks: tuple[Sink, ...] = self.direction.allowed_sinks
        self._clock = clock

        self._lock = threading.Lock()
        self._cond = threading.Condition(self._lock)
        self._queue: deque[Segment] = deque()
        self._state = SessionState.IDLE
        self._closed = False
        self._seq = 0
        self._context: deque[str] = deque(maxlen=self.context_size or 1)
        self._active_requests = 0
        self._inflight: set[str] = set()
        self.stats = SessionStats()
        self.cancellation = CancellationManager(clock=clock)

    # ---------- identity ----------
    @property
    def state(self) -> SessionState:
        with self._lock:
            return self._state

    def _set_state(self, state: SessionState) -> None:
        with self._lock:
            self._state = state

    @property
    def queue_depth(self) -> int:
        with self._lock:
            return len(self._queue)

    def next_seq(self) -> int:
        """Session-local segment number (never shared between directions)."""
        with self._lock:
            self._seq += 1
            return self._seq

    # ---------- queue ----------
    def submit(self, segment: Segment) -> bool:
        """Admit a segment or reject it explicitly (counted, never silent).

        Partials are dropped first under pressure; a final is rejected with
        ``rejected_full`` and stays the caller's responsibility.
        """
        with self._cond:
            if self._closed or self._state in (SessionState.CANCELLED,
                                               SessionState.CLOSED):
                return False
            self.stats.submitted += 1
            if len(self._queue) >= self.queue_capacity:
                if segment.partial:
                    self.stats.dropped_partials += 1
                else:
                    self.stats.rejected_full += 1
                return False
            self._queue.append(segment)
            self.stats.accepted += 1
            self.stats.max_queue = max(self.stats.max_queue,
                                       len(self._queue))
            if self._state is SessionState.IDLE:
                self._state = SessionState.RUNNING
            self._cond.notify_all()
            return True

    def next_segment(self, timeout: float | None = None) -> Segment | None:
        """Blocking pop for the session worker; ``None`` on timeout/close."""
        deadline = None if timeout is None else self._clock() + max(0.0, timeout)
        with self._cond:
            while not self._queue:
                if self._closed:
                    return None
                remaining = (None if deadline is None
                             else max(0.0, deadline - self._clock()))
                if remaining is not None and remaining <= 0:
                    return None
                self._cond.wait(remaining)
            return self._queue.popleft()

    def drain(self) -> list[Segment]:
        """Remove and return every queued segment (used by cancel/close)."""
        with self._cond:
            items = list(self._queue)
            self._queue.clear()
            return items

    # ---------- requests ----------
    def begin_request(self, request_id: str, sink: Sink | None = None):
        token = self.cancellation.new_request(request_id,
                                              sink.value if sink else None)
        with self._lock:
            self._active_requests += 1
            self._inflight.add(str(request_id))
        return token

    def finish_request(self, request_id: str, *, ok: bool = True) -> None:
        self.cancellation.finish_request(request_id)
        with self._lock:
            self._active_requests = max(0, self._active_requests - 1)
            self._inflight.discard(str(request_id))
            if ok:
                self.stats.completed += 1

    def inflight_ids(self) -> tuple[str, ...]:
        with self._lock:
            return tuple(self._inflight)

    @property
    def active_requests(self) -> int:
        with self._lock:
            return self._active_requests

    @property
    def busy(self) -> bool:
        """True while a request is in flight or a final waits in the queue."""
        with self._lock:
            return self._active_requests > 0 or any(
                not seg.partial for seg in self._queue)

    # ---------- context ----------
    def context(self) -> tuple[str, ...]:
        """Recent source phrases of THIS direction (MT context)."""
        with self._lock:
            return tuple(self._context)

    def remember(self, text: str) -> None:
        text = (text or "").strip()
        if not text or self.context_size == 0:
            return
        with self._lock:
            self._context.append(text)

    # ---------- cancel / close ----------
    def cancel(self, reason: CancelReason = CancelReason.STOPPED) -> int:
        """Cancel this session only; returns discarded queued segments.

        The other direction's session token, queue and in-flight request are
        untouched.
        """
        with self._cond:
            self.cancellation.cancel_all(reason)
            discarded = len(self._queue)
            self._queue.clear()
            self.stats.cancelled += discarded
            if self._state is not SessionState.CLOSED:
                self._state = SessionState.CANCELLED
            self._cond.notify_all()
        return discarded

    def reset(self) -> None:
        """Open a fresh cancellation epoch after a cancel (restart)."""
        with self._cond:
            self.cancellation.new_session(CancelReason.SUPERSEDED)
            if self._state is SessionState.CANCELLED:
                self._state = SessionState.IDLE
            self._cond.notify_all()

    def close(self) -> None:
        with self._cond:
            self._closed = True
            self._state = SessionState.CLOSED
            self.cancellation.cancel_all(CancelReason.SHUTDOWN)
            self._queue.clear()
            self._cond.notify_all()

    def mark_failed(self, error: str = "") -> None:
        with self._lock:
            self.stats.errors += 1
            self._state = SessionState.FAILED

    # ---------- telemetry ----------
    def snapshot(self) -> dict:
        with self._lock:
            return {
                "session_id": self.session_id,
                "direction": self.direction.value,
                "source_lang": self.source_lang,
                "target_lang": self.target_lang,
                "state": self._state.value,
                "queue": len(self._queue),
                "capacity": self.queue_capacity,
                "seq": self._seq,
                "active_requests": self._active_requests,
                "context_len": len(self._context),
                "sinks": [s.value for s in self.sinks],
                "cancel": self.cancellation.snapshot(),
                "stats": self.stats.as_dict(),
            }


__all__ = [
    "Direction", "SessionState", "Segment", "SessionIds", "SessionStats",
    "StreamSession",
]
