"""M-04 ``core.scheduler`` - StreamingScheduler contract.

Contract: ``Documentation/REPORTS/STREAMING_ENGINE_CONTRACTS.md`` §M-04.

Absorbs:

* ``tools/synth_scheduler.SynthesisScheduler`` - the one permanent worker,
  bounded job queue (8), explicit busy rejection, per-job timeline and
  cancel receipts; the scheduler is its successor, not a parallel owner;
* ``Engine._incoming_jobs`` (cap 3, merge on overflow) + ``_incoming_worker``;
* ``LiveEngine._queue`` / ``_pump_queue`` / ``_pump_guard`` (GUI ingress,
  max 3, drop oldest) - ingress becomes explicit reject + reason;
* ``_TtsGate`` admission (priority OUT before IN) - the gate stays a
  primitive inside the scheduler/lifecycle.

Responsibilities: admission (bounded per-sink queues), priority selection,
credit from ACK, lookahead suspension, preemption at clause seams, merge of
same-voice requests, and exactly one terminal event per request.

The scheduler owns *request state*; it never owns playback queues or played
offsets (buffer/ledger do) and never computes ``played_ms`` from pushes.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Mapping, Protocol

from .cancellation import CancelToken, CancelReason
from .types import Sink, StreamRequest


class RequestState(StrEnum):
    """Per-request FSM (contracts §state machines; design §7.2)."""

    QUEUED = "queued"              # admitted, waiting for the model gate
    CONDITIONING = "conditioning"  # gate held, conditioning resolving
    SYNTHESIZING = "synthesizing"  # backend.stream() is being pulled
    BUFFERED = "buffered"          # all chunks pushed, playback not started
    PLAYING = "playing"           # device callback is consuming the request
    DRAINING = "draining"         # generation done, playing the tail
    DONE = "done"                 # played out (or explicitly flushed)
    CANCELLED = "cancelled"       # cooperative cancel; not an error
    FAILED = "failed"             # no audio delivered
    PARTIAL_FAILED = "partial_failed"  # some audio delivered, then error
    FLUSHED = "flushed"           # sink flush discarded the unplayed tail


#: Legal transitions. Terminal states have no outgoing edge; a reused
#: request_id opens a NEW lifecycle through the registered-ACK barrier and
#: the ledger's ``reopen``, it never "un-terminates" the old record.
REQUEST_TRANSITIONS: dict[RequestState, frozenset[RequestState]] = {
    RequestState.QUEUED: frozenset({
        RequestState.CONDITIONING, RequestState.CANCELLED,
        RequestState.FAILED}),
    RequestState.CONDITIONING: frozenset({
        RequestState.SYNTHESIZING, RequestState.CANCELLED,
        RequestState.FAILED}),
    RequestState.SYNTHESIZING: frozenset({
        RequestState.BUFFERED, RequestState.CANCELLED,
        RequestState.FAILED, RequestState.PARTIAL_FAILED}),
    RequestState.BUFFERED: frozenset({
        RequestState.PLAYING, RequestState.CANCELLED,
        RequestState.FLUSHED, RequestState.FAILED}),
    RequestState.PLAYING: frozenset({
        RequestState.DRAINING, RequestState.CANCELLED,
        RequestState.FLUSHED, RequestState.FAILED}),
    RequestState.DRAINING: frozenset({
        RequestState.DONE, RequestState.FLUSHED, RequestState.FAILED}),
    RequestState.DONE: frozenset(),
    RequestState.CANCELLED: frozenset(),
    RequestState.FAILED: frozenset(),
    RequestState.PARTIAL_FAILED: frozenset(),
    RequestState.FLUSHED: frozenset(),
}

TERMINAL_REQUEST_STATES = frozenset(
    state for state, nxt in REQUEST_TRANSITIONS.items() if not nxt)


def can_transition(src: RequestState, dst: RequestState) -> bool:
    return dst in REQUEST_TRANSITIONS.get(src, frozenset())


def is_terminal(state: RequestState) -> bool:
    return state in TERMINAL_REQUEST_STATES


class Outcome(StrEnum):
    """Terminal outcome carried by ``stream_end`` / ``done``."""

    DONE = "done"
    PARTIAL_FAILED = "partial_failed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    FLUSHED = "flushed"


#: RequestState -> wire outcome. Exactly one terminal event is emitted.
OUTCOME_OF_STATE: dict[RequestState, Outcome] = {
    RequestState.DONE: Outcome.DONE,
    RequestState.PARTIAL_FAILED: Outcome.PARTIAL_FAILED,
    RequestState.FAILED: Outcome.FAILED,
    RequestState.CANCELLED: Outcome.CANCELLED,
    RequestState.FLUSHED: Outcome.FLUSHED,
}


@dataclass(frozen=True)
class CreditWindow:
    """ACK-driven flow control parameters (I-03 / design §5.9).

    The scheduler may produce while ``outstanding_ms`` (produced but not
    played) is below ``max_lookahead_ms``. ACK cadence and the stall timeout
    are policy, not constants.
    """

    max_lookahead_ms: int = 1500
    ack_interval_ms: int = 200
    ack_audio_ms: int = 500
    ack_timeout_s: float = 3.0
    low_watermark_ms: int = 250

    def outstanding_ms(self, produced_frames: int, played_frames: int,
                       sample_rate: int) -> float:
        from .types import frames_to_ms
        return frames_to_ms(max(0, int(produced_frames)
                                - int(played_frames)), sample_rate)

    def has_credit(self, produced_frames: int, played_frames: int,
                   sample_rate: int) -> bool:
        return (self.outstanding_ms(produced_frames, played_frames,
                                    sample_rate)
                < float(self.max_lookahead_ms))

    def ack_due(self, now: float, last_ack_ts: float,
                last_ack_audio_ms: float = 0.0) -> bool:
        if now - last_ack_ts >= self.ack_interval_ms / 1000.0:
            return True
        return last_ack_audio_ms >= self.ack_audio_ms

    def stalled(self, now: float, last_ack_ts: float) -> bool:
        return now - last_ack_ts > self.ack_timeout_s


def merge_texts(existing: StreamRequest, new: StreamRequest) -> str | None:
    """Merge policy for queue overflow (absorbs ``_incoming_jobs`` merge).

    Two requests can be merged only when they target the same sink, language
    and voice profile - otherwise concatenating would speak the peer's
    phrase in the wrong language/voice. Returns the merged text or None.
    """
    if existing.sink != new.sink or existing.lang != new.lang:
        return None
    if existing.voice_profile != new.voice_profile:
        return None
    left = (existing.text or "").strip()
    right = (new.text or "").strip()
    if not left:
        return right or None
    if not right:
        return left
    return f"{left} {right}"


@dataclass
class SchedulerStats:
    """Numbers only; no text, no audio."""

    submitted: int = 0
    admitted: int = 0
    rejected_full: int = 0
    merged: int = 0
    started: int = 0
    completed: int = 0
    cancelled: int = 0
    errors: int = 0
    credit_stalls: int = 0
    gate_wait_ms_last: int = 0
    queue_depth: dict[str, int] = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {
            "submitted": self.submitted, "admitted": self.admitted,
            "rejected_full": self.rejected_full, "merged": self.merged,
            "started": self.started, "completed": self.completed,
            "cancelled": self.cancelled, "errors": self.errors,
            "credit_stalls": self.credit_stalls,
            "gate_wait_ms_last": self.gate_wait_ms_last,
            "queue_depth": dict(self.queue_depth),
        }


class StreamingScheduler(Protocol):
    """Engine-host request scheduler (implemented in a later phase)."""

    def submit(self, request: StreamRequest) -> CancelToken:
        """Admit or reject; the token is the request's cancellation handle.

        Rejection is explicit (``QueueFull`` with a reason) - never a silent
        drop. Admission respects per-sink caps and priority.
        """
        ...

    def cancel(self, request_id: str,
               reason: CancelReason = CancelReason.STOPPED) -> bool:
        ...

    def cancel_sink(self, sink: Sink,
                    reason: CancelReason = CancelReason.STOPPED) -> int:
        ...

    def ack(self, event: Mapping[str, object]) -> None:
        """Apply one validated ACK event (consumer facts only)."""
        ...

    def flush(self, sink: Sink,
              reason: CancelReason = CancelReason.FLUSHED) -> int:
        """Discard unplayed audio at a sink; returns discarded frames."""
        ...

    def start(self) -> None:
        ...

    def stop(self, timeout: float = 5.0) -> None:
        ...

    def stats(self) -> SchedulerStats:
        ...


def select_next(candidates: list[StreamRequest],
                supported: dict[str, bool] | None = None,
                ready: dict[str, bool] | None = None) -> StreamRequest | None:
    """Deterministic selection: priority, then arrival, then seq.

    A waiting higher-priority request always beats a lower one (the
    ``_TtsGate`` guarantee), but unsupported/not-ready requests are skipped
    without consuming the model. Pure function so the ordering rule is
    testable before the scheduler exists.
    """
    pool = [r for r in candidates
            if (supported is None or supported.get(r.request_id, True))
            and (ready is None or ready.get(r.request_id, True))]
    if not pool:
        return None
    return min(pool, key=lambda r: (int(r.priority), r.created_ts, r.seq,
                                    r.request_id))


__all__ = [
    "RequestState", "REQUEST_TRANSITIONS", "TERMINAL_REQUEST_STATES",
    "can_transition", "is_terminal", "Outcome", "OUTCOME_OF_STATE",
    "CreditWindow", "merge_texts", "SchedulerStats", "StreamingScheduler",
    "select_next",
]
