"""M-08 ``core.cancellation`` - CancelToken, reasons, cancellation manager.

Contract: ``Documentation/REPORTS/STREAMING_ENGINE_CONTRACTS.md`` §M-08.

Absorbs three integer guards that today live in different files:

* ``Engine.gen`` / ``_bump_gen(reason)`` (engine) - a global epoch that
  invalidates stale results after a language/mode/model/direction change.
  Becomes a *session* token: ``cancel_all(reason)``.
* ``LiveEngine._incoming_floor`` / ``_clear_incoming`` (GUI) - cuts chunks
  of cancelled incoming phrases. Becomes per-request cancellation keyed by
  ``request_id``, never by a global number.
* ``synth_scheduler.CancelToken`` - the M3 worker token; its
  ``is_set()``/``wait()`` surface is kept so ``_TtsGate.acquire(cancel=...)``
  keeps working unchanged during migration.

Semantics:

* Hierarchy: session token -> request tokens. A model switch/shutdown
  cancels the session, which cancels every request.
* Cooperative and idempotent; the **first reason wins** and is never
  overwritten.
* Cancellation is not an error: the outcome is ``CANCELLED`` and the UI
  gets ``done(cancelled=True)``.
* Played samples are never "unplayed": cancellation only marks the
  boundary; the buffer discards ``offset >= played``.
"""

from __future__ import annotations

import threading
import time
from collections import OrderedDict
from enum import StrEnum

from .errors import RequestCancelled


class CancelReason(StrEnum):
    """Why something was cancelled. Stable strings - they go into metrics."""

    SUPERSEDED = "superseded"          # a newer request for the same sink
    STOPPED = "stopped"                # the user pressed stop
    LANGUAGE_CHANGED = "language_changed"
    VOICE_CHANGED = "voice_changed"
    MODEL_SWITCHED = "model_switched"
    QUEUE_OVERFLOW = "queue_overflow"
    SHUTDOWN = "shutdown"
    TIMEOUT = "timeout"
    FLUSHED = "flushed"                # playback flush at the sink
    BACKEND_ERROR = "backend_error"
    PLAYBACK_DEVICE_LOST = "playback_device_lost"


class CancelToken:
    """Thread-safe cancellation signal with a first-wins reason.

    Duck-compatible with ``threading.Event`` where the existing code uses
    ``cancel.is_set()`` (``_TtsGate.acquire``, ``BoundedPcmQueue.push``) and
    with ``synth_scheduler.CancelToken`` (``is_set``/``wait``/``reason``/
    ``cancelled_ts``), so migration can wrap the old integer guards without
    changing their call sites.
    """

    __slots__ = ("_event", "_reason", "_cancelled_ts", "_lock")

    def __init__(self) -> None:
        self._event = threading.Event()
        self._reason: CancelReason | None = None
        self._cancelled_ts = 0.0
        self._lock = threading.Lock()

    def cancel(self, reason: CancelReason | str = CancelReason.STOPPED,
               ts: float | None = None) -> bool:
        """Set the signal; returns True only for the first cancel."""
        reason = _as_reason(reason)
        with self._lock:
            first = not self._event.is_set()
            if first:
                self._reason = reason
                self._cancelled_ts = float(ts if ts is not None
                                          else time.monotonic())
            self._event.set()
            return first

    def is_set(self) -> bool:
        return self._event.is_set()

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    @property
    def reason(self) -> CancelReason | None:
        return self._reason

    @property
    def cancelled_ts(self) -> float:
        return self._cancelled_ts

    def wait(self, timeout: float | None = None) -> bool:
        return self._event.wait(timeout)

    def raise_if_cancelled(self) -> None:
        if self._event.is_set():
            raise RequestCancelled(self._reason or CancelReason.STOPPED)

    def __bool__(self) -> bool:
        return self._event.is_set()


def _as_reason(reason: CancelReason | str | None) -> CancelReason:
    if isinstance(reason, CancelReason):
        return reason
    try:
        return CancelReason(str(reason))
    except ValueError:
        return CancelReason.STOPPED


class CancellationManager:
    """Session/request token registry (single owner of cancel state).

    Bounded: at most ``max_requests`` live request entries. Finished
    requests are removed by ``finish_request``; the oldest *finished-free*
    entry is never silently evicted - ``overflow`` is counted instead and
    the token stays with its holder even after removal from the registry
    (removal only loses the ability to cancel it by id).
    """

    def __init__(self, clock=time.monotonic, max_requests: int = 256) -> None:
        self._clock = clock
        self._max_requests = max(1, int(max_requests))
        self._lock = threading.Lock()
        self._session = CancelToken()
        self._requests: "OrderedDict[str, tuple[CancelToken, str]]" = \
            OrderedDict()
        self.stats = {"sessions": 1, "created": 0, "finished": 0,
                      "cancelled": 0, "sink_cancelled": 0, "all_cancelled": 0,
                      "overflow": 0, "stale": 0}

    # ---------- creation ----------
    def new_session(self, reason: CancelReason = CancelReason.SUPERSEDED
                    ) -> CancelToken:
        """Start a new epoch: the previous session and all requests die."""
        with self._lock:
            old = self._session
            self._session = CancelToken()
            self.stats["sessions"] += 1
            pending = list(self._requests.items())
            self._requests.clear()
        old.cancel(reason)
        for _rid, (token, _sink) in pending:
            token.cancel(reason)
        return self._session

    @property
    def session(self) -> CancelToken:
        return self._session

    def new_request(self, request_id: str,
                    sink: str | None = None) -> CancelToken:
        """Create (or return) the token of one request.

        A request created after its session was cancelled starts cancelled:
        it can never outlive the epoch that spawned it.
        """
        rid = str(request_id)
        with self._lock:
            existing = self._requests.get(rid)
            if existing is not None:
                token, old_sink = existing
                if sink is not None and old_sink != str(sink):
                    self._requests[rid] = (token, str(sink))
                return token
            token = CancelToken()
            if self._session.is_set():
                token.cancel(self._session.reason or CancelReason.SUPERSEDED)
            if len(self._requests) >= self._max_requests:
                # Drop the oldest entry only if it is already cancelled or
                # finished; otherwise count an explicit overflow.
                victim = next(
                    ((k, v) for k, v in self._requests.items()
                     if v[0].is_set()), None)
                if victim is None:
                    self.stats["overflow"] += 1
                    return token
                self._requests.pop(victim[0], None)
            self._requests[rid] = (token, str(sink) if sink is not None else "")
            self.stats["created"] += 1
            return token

    def token(self, request_id: str) -> CancelToken | None:
        with self._lock:
            entry = self._requests.get(str(request_id))
            return entry[0] if entry is not None else None

    def finish_request(self, request_id: str) -> None:
        """Remove a finished request from the registry (token stays valid)."""
        with self._lock:
            if self._requests.pop(str(request_id), None) is not None:
                self.stats["finished"] += 1

    # ---------- cancellation ----------
    def cancel(self, request_id: str,
               reason: CancelReason = CancelReason.STOPPED) -> bool:
        token = self.token(request_id)
        if token is None:
            with self._lock:
                self.stats["stale"] += 1
            return False
        if token.cancel(reason):
            with self._lock:
                self.stats["cancelled"] += 1
            return True
        return False

    def cancel_sink(self, sink: str,
                    reason: CancelReason = CancelReason.STOPPED) -> int:
        with self._lock:
            tokens = [t for t, s in self._requests.values()
                      if s == str(sink)]
        count = sum(1 for token in tokens if token.cancel(reason))
        with self._lock:
            self.stats["sink_cancelled"] += count
        return count

    def cancel_all(self, reason: CancelReason = CancelReason.STOPPED) -> int:
        """Cancel every live request and the session (absorbs ``_bump_gen``)."""
        with self._lock:
            tokens = [t for t, _s in self._requests.values()]
            session = self._session
        count = sum(1 for token in tokens if token.cancel(reason))
        session.cancel(reason)
        with self._lock:
            self.stats["all_cancelled"] += 1
        return count

    # ---------- views ----------
    def live(self) -> int:
        with self._lock:
            return len(self._requests)

    def snapshot(self) -> dict:
        with self._lock:
            data = {"live": len(self._requests),
                    "session_cancelled": self._session.is_set(),
                    "session_reason": (self._session.reason.value
                                       if self._session.reason else ""),
                    "counters": dict(self.stats)}
        return data


__all__ = ["CancelReason", "CancelToken", "CancellationManager"]
