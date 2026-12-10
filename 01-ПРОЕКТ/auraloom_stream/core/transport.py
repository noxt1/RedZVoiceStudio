"""M-10 ``core.transport`` - I-03: additive ack / cancel / flush schemas.

Contract: ``Documentation/REPORTS/STREAMING_ENGINE_CONTRACTS.md`` §I-03.

Everything here is *additive* on JSON-lines protocol v3
(``app/live_client.py`` ``PROTOCOL_VERSION = 3``): old clients ignore unknown
messages and fields; no existing shape is renamed or removed.

Absorbs and freezes the M1 ACK contract (D-26, D-27, D-33, D-34):

* three ACK kinds only - ``registered``, ``buffered``, ``consumed``;
* fields ``request_id, epoch, sink_id, seq, kind, frames, sample_rate,
  timestamp`` plus optional ``event_ts, ack_emit_ts, callback_ts,
  last_take_ts`` (``ack_receive_ts`` exists only at the receiver);
* only ``consumed`` may increase ``played_ms``;
* ``epoch`` is the sink output-stream epoch (grows on reopen/rate change,
  never resets); ``seq`` is per (sender run, sink) and is never reused;
* ``buffered`` is a gauge, ``consumed`` is cumulative within an epoch with
  range ``(previous, frames]``.

New messages (this contract): ``cancel`` and ``flush`` app -> engine, and
``flush_receipt`` engine -> app. Their ordering rules are encoded in
:class:`AckOrdering` and in the validators below.
"""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
from typing import Mapping

#: Schema version of the additive messages in this module (not the IPC
#: protocol version, which stays 3).
TRANSPORT_SCHEMA_VERSION = 1

REGISTERED = "registered"
BUFFERED = "buffered"
CONSUMED = "consumed"
ACK_KINDS: tuple[str, ...] = (REGISTERED, BUFFERED, CONSUMED)

#: Wire fields of one ACK event, exactly as frozen in D-26.
ACK_FIELDS: tuple[str, ...] = (
    "request_id", "epoch", "sink_id", "seq", "kind", "frames",
    "sample_rate", "timestamp")
ACK_TIMESTAMP_FIELDS: tuple[str, ...] = (
    "event_ts", "ack_emit_ts", "callback_ts", "last_take_ts")

#: Cancel reasons accepted on the wire (superset of CancelReason values).
CANCEL_REASONS: tuple[str, ...] = (
    "superseded", "stopped", "language_changed", "voice_changed",
    "model_switched", "queue_overflow", "shutdown", "timeout", "flushed",
    "backend_error", "playback_device_lost")


def _as_int(value, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _is_count(value) -> bool:
    return (isinstance(value, int) and not isinstance(value, bool)
            and value >= 0)


# ---------------------------------------------------------------------------
# ACK
# ---------------------------------------------------------------------------


def validate_ack(msg: Mapping[str, object]) -> tuple[bool, str]:
    """Shape/range validation of one ACK event (semantics are the receiver's).

    Identical rules to ``app/playback_ack.validate_ack`` - the app keeps its
    implementation during migration; this is the contract it must satisfy.
    """
    if not isinstance(msg, Mapping):
        return False, "not_a_dict"
    if msg.get("cmd") not in (None, "ack"):
        return False, "not_ack"
    request_id = msg.get("request_id")
    if not isinstance(request_id, str) or not request_id:
        return False, "request_id"
    sink_id = msg.get("sink_id")
    if not isinstance(sink_id, str) or not sink_id:
        return False, "sink_id"
    if msg.get("kind") not in ACK_KINDS:
        return False, "kind"
    for field in ("epoch", "seq", "frames", "sample_rate"):
        value = msg.get(field)
        if not _is_count(value):
            return False, field
    if _as_int(msg.get("epoch")) < 1 or _as_int(msg.get("seq")) < 1:
        return False, "counter"
    if msg.get("kind") == CONSUMED and _as_int(msg.get("frames")) <= 0:
        return False, "frames"
    if msg.get("kind") == REGISTERED and _as_int(msg.get("frames")) != 0:
        # Registered carries no audio fact: it only opens the lifecycle.
        return False, "registered_frames"
    ts = msg.get("timestamp")
    if (not isinstance(ts, (int, float)) or isinstance(ts, bool)
            or float(ts) < 0.0):
        return False, "timestamp"
    for field in ACK_TIMESTAMP_FIELDS:
        value = msg.get(field)
        if value is None:
            continue
        if (not isinstance(value, (int, float)) or isinstance(value, bool)
                or float(value) < 0.0):
            return False, field
    return True, ""


@dataclass
class _AckState:
    epoch: int
    registered: bool = False
    consumed: int = 0
    buffered: int = -1
    sealed: bool = False
    final_consumed_allowed: bool = False


class AckOrdering:
    """Consumer-side ordering enforcer for ACK events (bounded memory).

    Rules (contract §I-03 / invariant I-10):

    * ``seq`` strictly increases per ``sink_id`` (duplicates and reordering
      are rejected, never applied);
    * ``registered`` is the first event of one ``(request_id, epoch)``
      lifecycle (reuse of a request_id needs a new registered barrier);
    * ``consumed.frames`` is cumulative within an epoch and strictly grows;
      ``buffered`` is a gauge;
    * an epoch never goes backwards for a request;
    * after :meth:`seal`, the request accepts at most one final ``consumed``
      event; ``buffered``/``registered`` of the sealed epoch are rejected.
      A new epoch for the same id opens a new lifecycle.

    ``observe`` returns ``(accepted, reason)``. A rejected ACK is a metrics
    violation - it never changes playback or audio.
    """

    def __init__(self, max_requests: int = 256) -> None:
        self._max = max(1, int(max_requests))
        self._states: "OrderedDict[tuple[str, int], _AckState]" = OrderedDict()
        self._last_seq: dict[str, int] = {}
        self._current_epoch: dict[str, int] = {}
        self.violations = 0
        self.accepted = 0
        self.rejected = 0
        self.duplicates = 0

    def _evict(self) -> None:
        while len(self._states) > self._max:
            key, state = next(iter(self._states.items()))
            if not state.sealed:
                break
            self._states.popitem(last=False)

    def seal(self, request_id: str, epoch: int) -> None:
        """Mark the terminal boundary (``stream_end`` / ``done``)."""
        state = self._states.get((str(request_id), int(epoch)))
        if state is not None:
            state.sealed = True
            state.final_consumed_allowed = True

    def observe(self, msg: Mapping[str, object]) -> tuple[bool, str]:
        ok, reason = validate_ack(msg)
        if not ok:
            self.rejected += 1
            return False, reason
        request_id = str(msg["request_id"])
        epoch = _as_int(msg["epoch"])
        seq = _as_int(msg["seq"])
        sink_id = str(msg["sink_id"])
        kind = str(msg["kind"])
        frames = _as_int(msg["frames"])

        last = self._last_seq.get(sink_id)
        if last is not None and seq <= last:
            self.duplicates += 1
            self.rejected += 1
            return False, "seq_regression"
        self._last_seq[sink_id] = seq

        current = self._current_epoch.get(request_id)
        if current is not None and epoch < current:
            self.rejected += 1
            return False, "stale_epoch"

        key = (request_id, epoch)
        state = self._states.get(key)
        if state is None:
            state = _AckState(epoch=epoch)
            self._states[key] = state
            self._current_epoch[request_id] = epoch
            self._evict()
        elif state.sealed and kind == BUFFERED:
            self.rejected += 1
            return False, "sealed"
        elif state.sealed and kind == REGISTERED:
            self.rejected += 1
            return False, "sealed"

        if kind == REGISTERED:
            if state.registered:
                self.duplicates += 1
                self.rejected += 1
                return False, "registered_twice"
            state.registered = True
        else:
            if not state.registered:
                self.rejected += 1
                return False, "no_registered_barrier"
            if kind == BUFFERED:
                state.buffered = frames
            elif kind == CONSUMED:
                if state.sealed:
                    if not state.final_consumed_allowed:
                        self.rejected += 1
                        return False, "post_terminal_consumed"
                    state.final_consumed_allowed = False
                if frames <= state.consumed:
                    self.rejected += 1
                    return False, "consumed_not_monotonic"
                state.consumed = frames
        self.accepted += 1
        return True, ""

    def consumed_frames(self, request_id: str, epoch: int) -> int:
        state = self._states.get((str(request_id), int(epoch)))
        return state.consumed if state is not None else 0

    def snapshot(self) -> dict:
        return {"requests": len(self._states), "accepted": self.accepted,
                "rejected": self.rejected, "duplicates": self.duplicates,
                "violations": self.violations}


# ---------------------------------------------------------------------------
# cancel
# ---------------------------------------------------------------------------


def cancel_message(request_id: str, reason: str = "stopped",
                   epoch: int | None = None,
                   legacy: Mapping[str, object] | None = None) -> dict:
    """Build an additive cancel command.

    ``request_id`` is the primary selector. During migration the legacy
    selectors (``seq`` / ``job_id`` / ``op_id`` / ``all``) may be carried in
    ``legacy`` so one message can target both the old scheduler and the new
    cancellation manager.
    """
    msg: dict = {"cmd": "cancel", "request_id": str(request_id or ""),
                 "reason": str(reason or "stopped")}
    if epoch is not None:
        msg["epoch"] = int(epoch)
    for key, value in dict(legacy or {}).items():
        if value is not None:
            msg[key] = value
    return msg


def validate_cancel(msg: Mapping[str, object]) -> tuple[bool, str]:
    if not isinstance(msg, Mapping) or msg.get("cmd") != "cancel":
        return False, "not_cancel"
    selectors = ("request_id", "seq", "job_id", "op_id")
    has_selector = any(msg.get(k) not in (None, "") for k in selectors)
    if not has_selector and not msg.get("all"):
        return False, "no_selector"
    reason = msg.get("reason")
    if reason is not None and str(reason) not in CANCEL_REASONS:
        return False, "reason"
    epoch = msg.get("epoch")
    if epoch is not None and not _is_count(epoch):
        return False, "epoch"
    return True, ""


# ---------------------------------------------------------------------------
# flush
# ---------------------------------------------------------------------------


def flush_message(sink: str, reason: str = "stopped",
                  epoch: int | None = None) -> dict:
    """Build an additive flush command: discard unplayed audio at a sink."""
    msg: dict = {"cmd": "flush", "sink": str(sink or ""),
                 "reason": str(reason or "stopped")}
    if epoch is not None:
        msg["epoch"] = int(epoch)
    return msg


def validate_flush(msg: Mapping[str, object]) -> tuple[bool, str]:
    if not isinstance(msg, Mapping) or msg.get("cmd") != "flush":
        return False, "not_flush"
    if not isinstance(msg.get("sink"), str) or not msg.get("sink"):
        return False, "sink"
    reason = msg.get("reason")
    if reason is not None and str(reason) not in CANCEL_REASONS:
        return False, "reason"
    epoch = msg.get("epoch")
    if epoch is not None and not _is_count(epoch):
        return False, "epoch"
    return True, ""


def flush_receipt(sink: str, discarded_frames: int, requests: int = 0,
                  epoch: int = 0) -> dict:
    """Engine answer to a flush: how much was discarded, never played."""
    return {"event": "flush_receipt", "sink": str(sink),
            "discarded_frames": int(max(0, discarded_frames)),
            "requests": int(max(0, requests)), "epoch": int(max(0, epoch)),
            "schema": TRANSPORT_SCHEMA_VERSION}


def validate_flush_receipt(msg: Mapping[str, object]) -> tuple[bool, str]:
    if not isinstance(msg, Mapping) or msg.get("event") != "flush_receipt":
        return False, "not_flush_receipt"
    if not isinstance(msg.get("sink"), str) or not msg.get("sink"):
        return False, "sink"
    for field in ("discarded_frames", "requests", "epoch"):
        if not _is_count(msg.get(field)):
            return False, field
    schema = msg.get("schema")
    if schema is not None and (not _is_count(schema)
                               or int(schema) != TRANSPORT_SCHEMA_VERSION):
        return False, "schema"
    return True, ""


# ---------------------------------------------------------------------------
# stream events (down direction)
# ---------------------------------------------------------------------------


def stream_start_event(request_id: str, op_id: str, seq: int, backend: str,
                       sample_rate: int, cond_hit: bool = False,
                       cond_ms: int = 0) -> dict:
    """Additive start event; existing clients ignore it."""
    return {"event": "stream_start", "request_id": str(request_id),
            "op_id": str(op_id or ""), "seq": int(seq),
            "backend": str(backend or ""), "sample_rate": int(sample_rate),
            "cond_hit": bool(cond_hit), "cond_ms": int(cond_ms)}


def stream_end_event(request_id: str, outcome: str, first_chunk_ms: int = 0,
                     synth_ms: int = 0, audio_ms: int = 0,
                     reason: str = "") -> dict:
    """The exactly-one terminal event for a request (never an ACK)."""
    return {"event": "stream_end", "request_id": str(request_id),
            "outcome": str(outcome), "first_chunk_ms": int(first_chunk_ms),
            "synth_ms": int(synth_ms), "audio_ms": int(audio_ms),
            "reason": str(reason or "")}


def stream_metrics_event(requests: list[dict]) -> dict:
    """Aggregate metrics event; records are privacy-linted before sending."""
    return {"event": "stream_metrics", "requests": list(requests or [])}


def validate_stream_end(msg: Mapping[str, object]) -> tuple[bool, str]:
    if not isinstance(msg, Mapping) or msg.get("event") != "stream_end":
        return False, "not_stream_end"
    if not isinstance(msg.get("request_id"), str) or not msg.get("request_id"):
        return False, "request_id"
    if str(msg.get("outcome") or "") not in (
            "done", "partial_failed", "failed", "cancelled", "flushed"):
        return False, "outcome"
    for field in ("first_chunk_ms", "synth_ms", "audio_ms"):
        if not _is_count(msg.get(field)):
            return False, field
    return True, ""


__all__ = [
    "TRANSPORT_SCHEMA_VERSION", "REGISTERED", "BUFFERED", "CONSUMED",
    "ACK_KINDS", "ACK_FIELDS", "ACK_TIMESTAMP_FIELDS", "CANCEL_REASONS",
    "validate_ack", "AckOrdering", "cancel_message", "validate_cancel",
    "flush_message", "validate_flush", "flush_receipt",
    "validate_flush_receipt", "stream_start_event", "stream_end_event",
    "stream_metrics_event", "validate_stream_end",
]
