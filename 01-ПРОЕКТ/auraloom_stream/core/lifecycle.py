"""M-09 ``core.lifecycle`` - ModelLifecycle FSM + attempt generation.

Contract: ``Documentation/REPORTS/STREAMING_ENGINE_CONTRACTS.md`` §M-09.

Absorbs:

* ``switch_tts`` / ``_load_tts_backend`` / ``_warmup_tts`` /
  ``_discard_tts_attempt`` (engine) - one FSM instead of a thread that holds
  the gate for 7-20 s;
* ``_tts_seq`` + ``_tts_attempt_stale`` - :class:`AttemptGeneration`;
* ``tts_state`` events (STOPPED/LOADING/WARMING/READY/ERROR/MODEL_MISSING)
  - same vocabulary, now with explicit legal transitions.

Rules (D-24, design §5.8, §6.4):

* Exactly one backend instance exists; a switch is unload -> load -> warm,
  serialized by the model gate.
* **Cancel-before-switch:** before touching the model, cancel every request
  (``CancellationManager.cancel_all(MODEL_SWITCHED)``), wait for the synthesis
  boundary with a bounded drain timeout, then acquire the gate with a token
  and a timeout - never an unbounded, non-cancellable acquire.
* **Attempt generation:** every switch attempt gets a new number; a stale
  attempt may never publish READY, may never overwrite the current backend
  and its resources are discarded under the gate.
* ``READY`` only after a warm-up synthesis that produced real audio; the
  warm-up is excluded from metrics (SR-14).
* ``MODEL_MISSING`` is not ``ERROR``: ASR/MT keep working and the engine stays
  alive.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from enum import IntEnum, StrEnum
from typing import Protocol, runtime_checkable

from .backend import TTSBackend
from .cancellation import CancelToken


class LifecycleState(StrEnum):
    UNLOADED = "UNLOADED"
    LOADING = "LOADING"
    WARMING = "WARMING"
    READY = "READY"
    SWITCHING = "SWITCHING"
    UNLOADING = "UNLOADING"
    ERROR = "ERROR"
    MODEL_MISSING = "MODEL_MISSING"


#: Legal FSM edges. Anything not listed is a bug, not a retry.
LIFECYCLE_TRANSITIONS: dict[LifecycleState, frozenset[LifecycleState]] = {
    LifecycleState.UNLOADED: frozenset({LifecycleState.LOADING}),
    LifecycleState.LOADING: frozenset({
        LifecycleState.WARMING, LifecycleState.ERROR,
        LifecycleState.MODEL_MISSING}),
    LifecycleState.WARMING: frozenset({
        LifecycleState.READY, LifecycleState.ERROR,
        LifecycleState.MODEL_MISSING}),
    LifecycleState.READY: frozenset({
        LifecycleState.SWITCHING, LifecycleState.UNLOADING,
        LifecycleState.MODEL_MISSING, LifecycleState.ERROR}),
    LifecycleState.SWITCHING: frozenset({
        LifecycleState.UNLOADING, LifecycleState.ERROR}),
    LifecycleState.UNLOADING: frozenset({LifecycleState.UNLOADED}),
    LifecycleState.ERROR: frozenset({
        LifecycleState.LOADING, LifecycleState.UNLOADED}),
    LifecycleState.MODEL_MISSING: frozenset({
        LifecycleState.LOADING, LifecycleState.UNLOADED}),
}


def can_transition(src: LifecycleState, dst: LifecycleState) -> bool:
    return dst in LIFECYCLE_TRANSITIONS.get(src, frozenset())


class AttemptGeneration:
    """Monotonic attempt number (absorbs ``_tts_seq`` + staleness check).

    A load attempt is valid only while its number equals the current one.
    Checked *before every state publication*: a slow load that finishes
    after a newer switch must be discarded, not announced as READY.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._seq = 0

    def begin(self) -> int:
        with self._lock:
            self._seq += 1
            return self._seq

    def current(self) -> int:
        with self._lock:
            return self._seq

    def is_current(self, attempt: int) -> bool:
        with self._lock:
            return int(attempt) == self._seq


class GatePriority(IntEnum):
    """Same numeric order as ``_TtsGate.PRIO_OUT`` / ``PRIO_IN``."""

    OUT = 0
    IN = 1


@runtime_checkable
class ModelGate(Protocol):
    """Priority latch around the single model (absorbs ``_TtsGate``).

    ``acquire`` must be cancellable (token checked in the wait loop) and
    bounded (timeout mandatory for lifecycle operations). The condition
    variable implementation stays the same during migration; only its
    callers change.
    """

    def acquire(self, priority: GatePriority = GatePriority.OUT,
                token: CancelToken | None = None,
                timeout: float | None = None) -> bool:
        ...

    def release(self) -> None:
        ...

    @property
    def wait_ms(self) -> int:
        ...


@dataclass(frozen=True)
class SwitchPolicy:
    """Timeouts of one cancellable switch transaction (never unbounded)."""

    drain_timeout_s: float = 2.0
    gate_timeout_s: float = 10.0
    load_timeout_s: float = 120.0
    warmup_timeout_s: float = 120.0

    def __post_init__(self) -> None:
        for name in ("drain_timeout_s", "gate_timeout_s", "load_timeout_s",
                     "warmup_timeout_s"):
            if float(getattr(self, name)) <= 0:
                raise ValueError(f"{name} must be > 0")


@dataclass
class LifecycleSnapshot:
    state: str = LifecycleState.UNLOADED.value
    backend_id: str = ""
    attempt: int = 0
    last_error: str = ""
    load_ms: int = 0
    warmup_ms: int = 0
    changed_ts: float = 0.0

    def as_dict(self) -> dict:
        return {"state": self.state, "backend": self.backend_id,
                "attempt": self.attempt, "last_error": self.last_error[:200],
                "load_ms": self.load_ms, "warmup_ms": self.warmup_ms,
                "changed_ts": self.changed_ts}


class ModelLifecycle(Protocol):
    """Engine-host owner of the one backend instance."""

    def select(self, backend_id: str) -> bool:
        """Request an asynchronous switch; returns False if rejected fast.

        The IPC command returns immediately (no 7-20 s wait); requests that
        arrive during the switch are rejected with a ``tts_switching``
        reason instead of queueing behind the load.
        """
        ...

    def ensure_ready(self, backend_id: str, token: CancelToken | None = None,
                     timeout: float | None = None) -> TTSBackend:
        """Wait for (or start) the switch and return the ready backend."""
        ...

    def unload(self) -> None:
        ...

    def state(self) -> LifecycleState:
        ...

    def last_error(self) -> str:
        ...

    def attempt(self) -> int:
        ...

    def snapshot(self) -> LifecycleSnapshot:
        ...


def switch_steps() -> tuple[str, ...]:
    """The frozen switch transaction order - used by the contract test.

    Each step names the mechanism it absorbs, so the sequence can be
    reviewed against ``switch_tts`` line by line during migration.
    """
    return (
        "cancel_all(MODEL_SWITCHED)",       # Engine.gen bump / queued jobs
        "wait_synthesis_boundary(drain)",   # bounded, never unbounded join
        "gate.acquire(OUT, token, timeout)",  # _TtsGate, now cancellable
        "attempt = attempts.begin()",       # _tts_seq += 1
        "unload_old(); invalidate_conditioning(old)",
        "load_new()",                      # _load_tts_backend
        "warmup_new()",                    # _warmup_tts: real audio only
        "if not attempts.is_current(attempt): discard; return",
        "publish(READY)",                  # tts_state / tts_ready
        "gate.release()",
    )


__all__ = [
    "LifecycleState", "LIFECYCLE_TRANSITIONS", "can_transition",
    "AttemptGeneration", "GatePriority", "ModelGate", "SwitchPolicy",
    "LifecycleSnapshot", "ModelLifecycle", "switch_steps",
]
