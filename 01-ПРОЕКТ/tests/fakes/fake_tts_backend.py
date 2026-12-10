"""FakeTTSBackend - deterministic synthetic TTS source for L1/L2 tests.

What it is
----------
A scriptable in-process stand-in for a streaming TTS backend: no torch, no
model weights, no GPU, no audio device. It emits mono float32 PCM
``AudioChunk`` objects on an injected clock and records an event log (emit
time, frames, sample offset, request id, generation), so chunk assembly,
cancellation, flush, backpressure, underrun accounting and error recovery can
be tested deterministically.

What it is NOT
--------------
It never substitutes real inference or hardware validation. L1/L2 results from
this Fake cannot raise an L3 (real GPU inference), L4 (physical T7 / end-to-end
playback) or L5 (soak / human listening) claim. See ``tests/streaming/README.md``.

Contract binding (Wave 2, D-FAKE-1)
----------------------------------
This Fake implements the real ``auraloom_stream.core.backend.TTSBackend``
protocol - no parallel protocol and no private copies of the contract types:

* ``capabilities()`` returns B's ``BackendCapabilities``;
* ``stream(text, lang, params, token)`` yields B's ``AudioChunk`` and honours
  B's ``CancelToken`` at every checkpoint (no chunk after the token is set);
* ``prepare_conditioning`` returns B's ``ConditioningArtifact``;
* ``stats()`` returns B's ``BackendStats``;
* ``load`` / ``set_conditioning`` / ``warmup`` / ``synth`` / ``unload`` follow
  the I-01 operation order.

The internal ``cancel()`` / ``flush()`` events are kept **only as fault
drivers** for buffer/playback tests - they are not the contract path and the
contract tests never use them. ``generation`` is an event-log namespace, not a
session lifecycle: the session/request hierarchy is B's
``CancellationManager`` and the token passed into ``stream()``.

``FakeScenario`` script controls first-chunk delay, cadence, chunk sizes,
jitter (seeded), capabilities, hold-back, fault injection (error, duplicate,
drop, reorder) and gates for cross-thread tests. ``ManualClock`` is the
default, so no test sleeps on wall time.
"""

from __future__ import annotations

import hashlib
import json
import random
import threading
import time
from dataclasses import dataclass, field, replace
from typing import Iterator

import numpy as np

from auraloom_stream.core.backend import (
    BackendCapabilities,
    BackendStats,
)
from auraloom_stream.core.conditioning import (
    ConditioningArtifact,
    new_artifact,
)
from auraloom_stream.core.types import (
    AudioChunk,
    EMPTY_PARAMS,
    ReferenceInput,
    StreamingMode,
    SynthParams,
)

# ---------------------------------------------------------------------------
# Capabilities
# ---------------------------------------------------------------------------

INCREMENTAL = "incremental"
CLAUSE = "clause"
ONESHOT = "oneshot"
CAPABILITIES = (INCREMENTAL, CLAUSE, ONESHOT)

_STREAMING_MODE = {
    INCREMENTAL: StreamingMode.INCREMENTAL,
    CLAUSE: StreamingMode.CLAUSE,
    ONESHOT: StreamingMode.ONESHOT,
}

# ---------------------------------------------------------------------------
# Event kinds
# ---------------------------------------------------------------------------

EV_START = "start"
EV_CHUNK = "chunk"
EV_GAP = "gap"
EV_ERROR = "error"
EV_CANCEL = "cancel"
EV_FLUSH = "flush"
EV_DONE = "done"
EV_RESTART = "restart"
EV_WARMUP = "warmup"

# Exactly one of these must appear per request generation.
TERMINAL_EVENTS = frozenset({EV_DONE, EV_CANCEL, EV_ERROR, EV_FLUSH})

# Fault kinds a scripted row may inject.
FAULT_DUPLICATE = "duplicate"
FAULT_DROP = "drop"
FAULT_REORDER = "reorder"
FAULTS = (FAULT_DUPLICATE, FAULT_DROP, FAULT_REORDER)


class GenerationError(RuntimeError):
    """Injected failure while producing a chunk (synthetic)."""


class DecodeError(GenerationError):
    """Injected decode failure (synthetic)."""


# ---------------------------------------------------------------------------
# Clocks
# ---------------------------------------------------------------------------

class ManualClock:
    """Virtual monotonic clock: ``sleep`` advances time instantly.

    Deterministic: no wall-clock wait, no scheduler influence. This is the
    default clock of the Fake.
    """

    def __init__(self, start_ms: float = 0.0) -> None:
        self._now = float(start_ms)

    def now_ms(self) -> float:
        return self._now

    def sleep(self, ms: float) -> None:
        ms = float(ms)
        if ms > 0.0:
            self._now += ms

    def advance(self, ms: float) -> None:
        self.sleep(ms)


class RealClock:
    """Wall clock for concurrency tests only; every sleep is capped.

    The cap keeps fault scenarios (for example a 5 s stall) fast: the Fake is
    not measuring latency here, it only needs the thread to make progress.
    """

    def __init__(self, cap_ms: float = 5.0) -> None:
        self._t0 = time.monotonic()
        self._cap = float(cap_ms)

    def now_ms(self) -> float:
        return (time.monotonic() - self._t0) * 1000.0

    def sleep(self, ms: float) -> None:
        ms = min(max(0.0, float(ms)), self._cap)
        if ms > 0.0:
            time.sleep(ms / 1000.0)


# ---------------------------------------------------------------------------
# PCM content
# ---------------------------------------------------------------------------

_LCG_MULTIPLIER = 2654435761
_LCG_MOD = 1 << 32


def pcm_for_range(start_frame: int, frames: int) -> np.ndarray:
    """Deterministic float32 PCM for global frames ``[start, start+frames)``.

    The value depends on the global frame index, so a chunk carries its own
    position: a duplicate or a reordered chunk does not equal the expected
    slice. Values are in [0, 1) - synthetic, never speech.
    """
    frames = int(frames)
    if frames <= 0:
        return np.zeros(0, dtype=np.float32)
    idx = np.arange(int(start_frame), int(start_frame) + frames, dtype=np.int64)
    values = ((idx * _LCG_MULTIPLIER) & (_LCG_MOD - 1)).astype(np.float64)
    return (values / float(_LCG_MOD)).astype(np.float32)


def expected_pcm(frames: int) -> np.ndarray:
    """The exact PCM a completed run of ``frames`` frames must assemble to."""
    return pcm_for_range(0, frames)


# ---------------------------------------------------------------------------
# Script
# ---------------------------------------------------------------------------

AUDIO = "audio"
ERROR = "error"
ERROR_GENERATION = "generation"
ERROR_DECODE = "decode"


@dataclass(frozen=True)
class ChunkRow:
    """One scripted step of a Fake generation.

    ``delay_ms`` is the silence before the row; ``gap_ms`` is an additional
    artificial gap (it drives underruns in the consumer and is logged as a
    ``gap`` event). ``gate`` optionally blocks the generator until the test
    sets it - the deterministic way to cancel from another thread.
    ``fault`` injects a contract violation (duplicate/drop/reorder) so the
    consumer-side detector can be proven.
    """

    frames: int = 240
    delay_ms: float = 10.0
    kind: str = AUDIO
    error_kind: str = ERROR_GENERATION
    gap_ms: float = 0.0
    gate: threading.Event | None = None
    fault: str = ""

    def __post_init__(self) -> None:
        if self.kind not in (AUDIO, ERROR):
            raise ValueError(f"unknown row kind: {self.kind!r}")
        if self.fault and self.fault not in FAULTS:
            raise ValueError(f"unknown fault: {self.fault!r}")
        if int(self.frames) < 0:
            raise ValueError("frames must be >= 0")
        if float(self.delay_ms) < 0.0 or float(self.gap_ms) < 0.0:
            raise ValueError("delays must be >= 0")

    @property
    def is_error(self) -> bool:
        return self.kind == ERROR


@dataclass(frozen=True)
class FakeScenario:
    """Declarative script for one Fake request.

    Defaults describe a steady incremental stream: 8 chunks of 240 frames
    (10 ms at 24 kHz), first chunk after 20 ms, then one chunk every 10 ms.
    ``rows`` - when given - is the script verbatim and ignores the capability
    grouping (explicit wins).
    """

    seed: int = 7
    text: str = "hola mundo"
    sample_rate: int = 24_000
    codebooks: int = 1
    capabilities: str = INCREMENTAL
    first_chunk_delay_ms: float = 20.0
    cadence_ms: float = 10.0
    chunk_frames: tuple[int, ...] = (240, 240, 240, 240, 240, 240, 240, 240)
    jitter_ms: float = 0.0
    clause_rows: int = 3
    rows: tuple[ChunkRow, ...] | None = None
    hold_back_ramp_ms: int = 0
    languages: tuple[str, ...] = ("en", "ru")

    def __post_init__(self) -> None:
        if self.capabilities not in CAPABILITIES:
            raise ValueError(f"unknown capabilities: {self.capabilities!r}")
        if int(self.sample_rate) <= 0:
            raise ValueError("sample_rate must be > 0")
        if int(self.codebooks) < 1:
            raise ValueError("codebooks must be >= 1")
        if int(self.hold_back_ramp_ms) < 0:
            raise ValueError("hold_back_ramp_ms must be >= 0")
        if self.rows is None:
            if not self.chunk_frames:
                raise ValueError("chunk_frames must not be empty")
            if any(int(f) <= 0 for f in self.chunk_frames):
                raise ValueError("chunk_frames must be > 0")

    # -- script -----------------------------------------------------------
    def script_rows(self) -> tuple[ChunkRow, ...]:
        """Expand the scenario into concrete rows (deterministic)."""
        if self.rows is not None:
            return tuple(self.rows)
        base = [ChunkRow(frames=int(f)) for f in self.chunk_frames]
        if self.capabilities == ONESHOT:
            base = [ChunkRow(frames=sum(r.frames for r in base))]
        elif self.capabilities == CLAUSE:
            grouped: list[ChunkRow] = []
            every = max(1, int(self.clause_rows))
            for i in range(0, len(base), every):
                grouped.append(
                    ChunkRow(frames=sum(r.frames for r in base[i:i + every])))
            base = grouped
        rng = random.Random(int(self.seed))
        rows: list[ChunkRow] = []
        for i, row in enumerate(base):
            if i == 0:
                delay = float(self.first_chunk_delay_ms) + float(
                    self.hold_back_ramp_ms)
            else:
                delay = float(self.cadence_ms)
                if float(self.jitter_ms) > 0.0:
                    delay += rng.uniform(-float(self.jitter_ms),
                                         float(self.jitter_ms))
                    delay = max(0.0, delay)
            rows.append(replace(row, delay_ms=delay))
        return tuple(rows)

    def audio_frames(self) -> int:
        return sum(r.frames for r in self.script_rows() if not r.is_error)

    def script_digest(self) -> str:
        payload = {
            "seed": int(self.seed),
            "sample_rate": int(self.sample_rate),
            "codebooks": int(self.codebooks),
            "capabilities": self.capabilities,
            "hold_back_ramp_ms": int(self.hold_back_ramp_ms),
            "rows": [
                {
                    "frames": int(r.frames),
                    "delay_ms": round(float(r.delay_ms), 6),
                    "kind": r.kind,
                    "error_kind": r.error_kind,
                    "gap_ms": round(float(r.gap_ms), 6),
                    "gated": r.gate is not None,
                    "fault": r.fault,
                }
                for r in self.script_rows()
            ],
        }
        blob = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(blob.encode("utf-8")).hexdigest()

    # -- presets ----------------------------------------------------------
    @classmethod
    def steady(cls, rows: int = 8, chunk_frames: int = 240,
               cadence_ms: float = 10.0, first_chunk_delay_ms: float = 20.0,
               **kwargs) -> "FakeScenario":
        return cls(chunk_frames=tuple([chunk_frames] * int(rows)),
                   cadence_ms=cadence_ms,
                   first_chunk_delay_ms=first_chunk_delay_ms, **kwargs)

    @classmethod
    def jittery(cls, seed: int = 11, rows: int = 12, jitter_ms: float = 4.0,
                 **kwargs) -> "FakeScenario":
        return cls(seed=seed, jitter_ms=jitter_ms,
                   chunk_frames=tuple([240] * int(rows)), **kwargs)

    @classmethod
    def burst_then_silence(cls, burst_rows: int = 6,
                           silence_ms: float = 500.0,
                           chunk_frames: int = 240,
                           **kwargs) -> "FakeScenario":
        """Fast burst (buffer pre-roll) followed by a long gap (underrun)."""
        rows = [ChunkRow(frames=chunk_frames,
                         delay_ms=5.0 if i == 0 else 0.0)
                for i in range(int(burst_rows))]
        rows.append(ChunkRow(frames=chunk_frames, gap_ms=silence_ms))
        rows.append(ChunkRow(frames=chunk_frames, delay_ms=10.0))
        return cls(rows=tuple(rows), **kwargs)

    # -- fault helpers ----------------------------------------------------
    def with_error_at(self, index: int,
                      error_kind: str = ERROR_GENERATION) -> "FakeScenario":
        rows = list(self.script_rows())
        index = max(0, min(int(index), len(rows)))
        rows.insert(index, ChunkRow(frames=0, delay_ms=float(self.cadence_ms),
                                    kind=ERROR, error_kind=error_kind))
        return replace(self, rows=tuple(rows))

    def with_fault_at(self, index: int, fault: str) -> "FakeScenario":
        rows = list(self.script_rows())
        if not 0 <= int(index) < len(rows):
            raise IndexError(index)
        rows[int(index)] = replace(rows[int(index)], fault=str(fault))
        return replace(self, rows=tuple(rows))

    def with_gate_at(self, index: int,
                     gate: threading.Event | None = None
                     ) -> tuple["FakeScenario", threading.Event]:
        gate = gate or threading.Event()
        rows = list(self.script_rows())
        if not 0 <= int(index) < len(rows):
            raise IndexError(index)
        rows[int(index)] = replace(rows[int(index)], gate=gate)
        return replace(self, rows=tuple(rows)), gate


# ---------------------------------------------------------------------------
# Event log
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class FakeEvent:
    """One observable event of the Fake's life."""

    seq: int
    kind: str
    t_ms: float
    request_id: str
    generation: int
    index: int = -1
    frames: int = 0
    sample_offset: int = 0
    reason: str = ""
    detail: dict = field(default_factory=dict)

    @property
    def is_terminal(self) -> bool:
        return self.kind in TERMINAL_EVENTS

    @property
    def discarded_frames(self) -> int:
        return int(self.detail.get("discarded_frames", 0))

    @property
    def checkpoint(self) -> str:
        return str(self.detail.get("checkpoint", ""))

    def to_dict(self) -> dict:
        return {
            "seq": int(self.seq),
            "kind": self.kind,
            "t_ms": float(self.t_ms),
            "request_id": self.request_id,
            "generation": int(self.generation),
            "index": int(self.index),
            "frames": int(self.frames),
            "sample_offset": int(self.sample_offset),
            "reason": self.reason,
            "detail": dict(self.detail),
        }


# ---------------------------------------------------------------------------
# Backend
# ---------------------------------------------------------------------------

class FakeStream:
    """Iterator wrapper that guarantees the generation is released.

    ``stream()`` returns this instead of a bare generator: closing a stream
    that was never started cannot run the generator's ``finally`` block, so
    the wrapper releases the generation explicitly (one terminal ``cancel``
    event, reason ``closed_before_start``).
    """

    def __init__(self, backend: "FakeTTSBackend", generator, generation: int):
        self._backend = backend
        self._gen = generator
        self._generation = generation
        self._closed = False

    def __iter__(self) -> "FakeStream":
        return self

    def __next__(self) -> AudioChunk:
        return next(self._gen)

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._gen.close()
        self._backend._release_unstarted(self._generation)

    def __enter__(self) -> "FakeStream":
        return self

    def __exit__(self, *exc_info) -> bool:
        self.close()
        return False


class FakeTTSBackend:
    """Deterministic synthetic backend implementing ``I-01`` for real.

    Single-request: ``stream()`` opens one generation, exactly one terminal
    event closes it, and a later ``stream()`` begins a new generation with no
    state carried over. ``restart()`` is the explicit reset between requests.
    """

    kind = "fake"
    backend_id = "fake"

    def __init__(self, scenario: FakeScenario | None = None,
                 clock: ManualClock | RealClock | None = None,
                 request_id: str = "req-1",
                 gate_timeout_s: float = 2.0) -> None:
        self.scenario = scenario or FakeScenario()
        self.clock = clock or ManualClock()
        self._request_prefix = str(request_id)
        self._lock = threading.RLock()
        self._cp_cond = threading.Condition(self._lock)
        self._events: list[FakeEvent] = []
        self._seq = 0
        self._generation = 0
        self._terminal: dict[int, str] = {}
        self._active = False
        self._cancel_ev: threading.Event | None = None
        self._flush_ev: threading.Event | None = None
        self._request_id = ""
        self._checkpoint = "not_started"
        self._last_handoff = -1
        self._delivered_frames = 0
        self._gate_timeout_s = float(gate_timeout_s)
        self._loaded = False
        self._conditioning: ConditioningArtifact | None = None
        self._conditioning_hits = 0
        self._warmup_pcm = np.zeros(0, dtype=np.float32)
        self._requested_device = ""
        self._started_generations: set[int] = set()
        self._last_token_reason = ""
        self._counters = {
            "requests": 0, "chunks": 0, "frames": 0, "errors": 0,
            "cancels_requested": 0, "flushes_requested": 0, "restarts": 0,
            "gate_timeouts": 0, "generator_closes": 0, "duplicates": 0,
            "drops": 0, "reorders": 0, "token_cancels": 0,
            "warmups": 0, "loads": 0, "unloads": 0,
        }

    # -- identity ---------------------------------------------------------
    @property
    def request_id(self) -> str:
        return self._request_id

    @property
    def generation(self) -> int:
        """Event-log namespace of the Fake - NOT a session lifecycle."""
        return self._generation

    @property
    def is_active(self) -> bool:
        with self._lock:
            return self._active

    @property
    def events(self) -> tuple[FakeEvent, ...]:
        with self._lock:
            return tuple(self._events)

    def event_dicts(self) -> list[dict]:
        return [ev.to_dict() for ev in self.events]

    def events_for(self, generation: int | None = None
                   ) -> tuple[FakeEvent, ...]:
        generation = self._generation if generation is None else generation
        return tuple(ev for ev in self.events if ev.generation == generation)

    def terminal_event(self, generation: int | None = None
                       ) -> FakeEvent | None:
        generation = self._generation if generation is None else generation
        for ev in reversed(self.events):
            if ev.generation == generation and ev.is_terminal:
                return ev
        return None

    def terminal_kind(self, generation: int | None = None) -> str | None:
        ev = self.terminal_event(generation)
        return ev.kind if ev is not None else None

    # -- I-01: capabilities -----------------------------------------------
    def capabilities(self) -> BackendCapabilities:
        mode = _STREAMING_MODE[self.scenario.capabilities]
        return BackendCapabilities(
            streaming=mode,
            native_sample_rate=int(self.scenario.sample_rate),
            languages=tuple(self.scenario.languages),
            chunk_ms_range=(10, 10),
            hot_voice_swap=True,
            deterministic=True,
            thread_safe=False,  # honest: I-01 promises no thread safety
            hold_back_ramp_ms=int(self.scenario.hold_back_ramp_ms),
            first_chunk_policy=("after_preroll"
                                if self.scenario.hold_back_ramp_ms else
                                "immediate"),
            metrics_marks=("T2", "T3", "T4", "T5", "T6", "T8"),
            finish_flush=True,
            conditioning_lifecycle="cached",
        )

    def supports(self, lang: str) -> bool:
        return (lang or "").lower().strip() in self.capabilities().languages

    # -- I-01: lifecycle --------------------------------------------------
    def prepare_conditioning(self, ref: ReferenceInput,
                             token=None) -> ConditioningArtifact:
        if token is not None:
            token.raise_if_cancelled()
        payload = {
            "speaker": np.arange(8, dtype=np.float32),
            "prefix": np.arange(16, dtype=np.float32),
        }
        return new_artifact(
            self.backend_id, ref, payload, reference_seconds=1.0,
            release_fn=self._release_conditioning_payload,
            size_bytes=96)

    def _release_conditioning_payload(self) -> None:
        # The cache owns the artifact; releasing it is the cache's decision.
        # This hook only proves the release path is idempotent.
        with self._lock:
            self._conditioning_hits += 0

    def load(self, cond: ConditioningArtifact, device: str = "cpu") -> None:
        with self._lock:
            self._loaded = True
            self._conditioning = cond
            self._requested_device = str(device or "")
            self._counters["loads"] += 1

    def set_conditioning(self, cond: ConditioningArtifact) -> bool:
        with self._lock:
            if not self._loaded:
                return False
            self._conditioning = cond
            self._conditioning_hits += 1
            return True

    def warmup(self, lang: str, token=None) -> bool:
        """Real (synthetic) test synthesis: never True without audio."""
        if token is not None:
            token.raise_if_cancelled()
        self.clock.sleep(5.0)
        self._warmup_pcm = pcm_for_range(0, 240)
        with self._lock:
            self._counters["warmups"] += 1
            self._emit(EV_WARMUP, generation=self._generation,
                       request_id=self._request_id or "warmup",
                       frames=int(self._warmup_pcm.size),
                       detail={"lang": str(lang),
                               "audio": bool(self._warmup_pcm.size)})
        return bool(self._warmup_pcm.size)

    def unload(self) -> None:
        with self._lock:
            self._counters["unloads"] += 1
            if self._active and self._cancel_ev is not None:
                self._cancel_ev.set()
                self._counters["cancels_requested"] += 1
            self._loaded = False
            self._conditioning = None
            self._warmup_pcm = np.zeros(0, dtype=np.float32)

    # -- I-01: synthesis --------------------------------------------------
    def stats(self) -> BackendStats:
        with self._lock:
            return BackendStats(
                engine="fake", loaded=bool(self._loaded),
                last_synth_ms=int(self._counters["frames"] * 1000
                                  / max(1, self.scenario.sample_rate)),
                first_chunk_ms=int(self.scenario.first_chunk_delay_ms),
                audio_seconds=round(self._counters["frames"]
                                    / float(self.scenario.sample_rate), 3),
                vram_mb=0.0, vram_allocated_mb=0.0,
                streaming=self.scenario.capabilities != ONESHOT,
                extra={"kind": self.kind,
                       "requested_device": self._requested_device,
                       "generation": int(self._generation),
                       "request_id": self._request_id,
                       "events": len(self._events),
                       "scenario_digest": self.scenario.script_digest(),
                       "script_frames": int(self.scenario.audio_frames()),
                       "model": None,
                       **{k: int(v) for k, v in self._counters.items()}})

    def snapshot(self) -> dict:
        with self._lock:
            data = self.stats().as_dict()
            data.update({
                "active": bool(self._active),
                "checkpoint": self._checkpoint,
                "last_handoff": int(self._last_handoff),
                "delivered_frames": int(self._delivered_frames),
                "terminal": self._terminal.get(self._generation),
                "cancel_requested": bool(self._cancel_ev
                                         and self._cancel_ev.is_set()),
                "flush_requested": bool(self._flush_ev
                                        and self._flush_ev.is_set()),
                "last_token_reason": self._last_token_reason,
                "conditioning": (self._conditioning.backend_id
                                 if self._conditioning is not None else ""),
            })
            return data

    # -- fault drivers (never the contract path) --------------------------
    def cancel(self, request_id: str | None = None, reason: str = "stop") -> bool:
        """Fault driver: request cooperative stop. Idempotent.

        Contract tests use B's ``CancelToken`` instead; this exists only for
        buffer/playback fault scenarios.
        """
        with self._lock:
            if not self._active or self._cancel_ev is None:
                return False
            if request_id is not None and str(request_id) != self._request_id:
                return False
            if self._cancel_ev.is_set():
                return True
            self._cancel_ev.set()
            self._counters["cancels_requested"] += 1
            return True

    def flush(self, request_id: str | None = None, reason: str = "flush") -> bool:
        """Fault driver: drop everything not handed off. Idempotent."""
        with self._lock:
            if not self._active or self._flush_ev is None:
                return False
            if request_id is not None and str(request_id) != self._request_id:
                return False
            if self._flush_ev.is_set():
                return True
            self._flush_ev.set()
            self._counters["flushes_requested"] += 1
            return True

    def restart(self, scenario: FakeScenario | None = None,
                request_id: str | None = None) -> None:
        """Reset between requests (refused while one is active)."""
        with self._lock:
            if self._active:
                raise RuntimeError(
                    "FakeTTSBackend.restart(): a stream is active; "
                    "cancel/flush and drain it first")
            if scenario is not None:
                self.scenario = scenario
            if request_id is not None:
                self._request_prefix = str(request_id)
            self._delivered_frames = 0
            self._last_handoff = -1
            self._set_checkpoint_locked("not_started")
            self._counters["restarts"] += 1

    def wait_checkpoint(self, prefix: str, timeout: float = 2.0) -> bool:
        """Block until the active checkpoint name starts with ``prefix``."""
        deadline = time.monotonic() + float(timeout)
        with self._cp_cond:
            while not self._checkpoint.startswith(prefix):
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return False
                self._cp_cond.wait(remaining)
            return True

    def _release_unstarted(self, generation: int) -> None:
        """Close bookkeeping for a stream closed before its first pull."""
        with self._lock:
            if (self._generation != generation or not self._active
                    or generation in self._started_generations):
                return
            self._terminate(
                generation, self._request_id, EV_CANCEL, index=-1,
                reason="closed_before_start",
                detail={"checkpoint": "not_started",
                        "discarded_frames": self.scenario.audio_frames()})
            self._active = False
            self._cancel_ev = None
            self._flush_ev = None
            self._set_checkpoint_locked("closed")

    # -- I-01: streaming --------------------------------------------------
    def stream(self, text: str = "", lang: str = "en",
               params: SynthParams | None = None,
               token=None) -> Iterator[AudioChunk]:
        with self._lock:
            if self._active:
                raise RuntimeError(
                    "FakeTTSBackend: a stream is already active; "
                    "cancel/flush it or call restart()")
            previous_terminal = self._terminal.get(self._generation)
            self._generation += 1
            generation = self._generation
            self._active = True
            self._cancel_ev = threading.Event()
            self._flush_ev = threading.Event()
            self._request_id = (
                self._request_prefix if generation == 1
                else f"{self._request_prefix}-g{generation}")
            self._delivered_frames = 0
            self._last_handoff = -1
            self._last_token_reason = ""
            self._set_checkpoint_locked("not_started")
            self._counters["requests"] += 1
        if previous_terminal is not None:
            self._emit(EV_RESTART, generation=generation,
                       request_id=self._request_id,
                       reason=str(previous_terminal),
                       detail={"previous_generation": generation - 1,
                               "previous_terminal": previous_terminal})
        rows = self.scenario.script_rows()
        return FakeStream(self, self._iterate(
            rows, generation, self._request_id, self._cancel_ev,
            self._flush_ev, token, text=str(text or ""), lang=str(lang or ""),
            params=params if params is not None else EMPTY_PARAMS),
            generation)

    def synth(self, text: str = "", lang: str = "en",
              params: SynthParams | None = None,
              token=None) -> np.ndarray:
        parts = [chunk.pcm for chunk in
                 self.stream(text=text, lang=lang, params=params, token=token)]
        if not parts:
            return np.zeros(0, dtype=np.float32)
        return np.concatenate(parts).astype(np.float32)

    # -- event helpers ----------------------------------------------------
    def _emit(self, kind: str, *, generation: int, request_id: str,
              index: int = -1, frames: int = 0, sample_offset: int = 0,
              reason: str = "", detail: dict | None = None) -> FakeEvent:
        with self._lock:
            self._seq += 1
            event = FakeEvent(
                seq=self._seq, kind=kind,
                t_ms=round(float(self.clock.now_ms()), 6),
                request_id=request_id, generation=generation,
                index=int(index), frames=int(frames),
                sample_offset=int(sample_offset), reason=str(reason),
                detail=dict(detail or {}))
            self._events.append(event)
            if kind in TERMINAL_EVENTS:
                self._terminal.setdefault(generation, kind)
            return event

    def _terminate(self, generation: int, request_id: str, kind: str, *,
                   index: int, reason: str, detail: dict) -> bool:
        """Emit the terminal event exactly once per generation."""
        with self._lock:
            if generation in self._terminal:
                return False
            self._emit(kind, generation=generation, request_id=request_id,
                       index=index, reason=reason, detail=detail)
            return True

    def _set_checkpoint_locked(self, name: str) -> None:
        self._checkpoint = str(name)
        self._cp_cond.notify_all()

    def _set_checkpoint(self, name: str) -> None:
        with self._cp_cond:
            self._set_checkpoint_locked(name)

    def _observe_control(self, generation: int, request_id: str, index: int,
                         remaining_frames: int, cancel_ev: threading.Event,
                         flush_ev: threading.Event, token) -> bool:
        """Return True when the request must stop at this checkpoint.

        Order: contract token first (the only mechanism on the contract
        path), then the internal fault drivers. Exactly one terminal event.
        """
        if token is not None and token.is_set():
            reason = getattr(token, "reason", None) or "stopped"
            self._last_token_reason = getattr(reason, "value", None) or str(reason)
            with self._lock:
                self._counters["token_cancels"] += 1
            self._terminate(
                generation, request_id, EV_CANCEL, index=index,
                reason=self._last_token_reason,
                detail={"checkpoint": self._checkpoint,
                        "discarded_frames": int(remaining_frames),
                        "mechanism": "token"})
            return True
        with self._lock:
            checkpoint = self._checkpoint
            last_handoff = self._last_handoff
        if cancel_ev.is_set():
            self._terminate(
                generation, request_id, EV_CANCEL, index=index,
                reason="cancelled",
                detail={"checkpoint": checkpoint,
                        "last_handoff": last_handoff,
                        "discarded_frames": int(remaining_frames),
                        "mechanism": "fault_driver"})
            return True
        if flush_ev.is_set():
            self._terminate(
                generation, request_id, EV_FLUSH, index=index,
                reason="flushed",
                detail={"checkpoint": checkpoint,
                        "last_handoff": last_handoff,
                        "discarded_frames": int(remaining_frames),
                        "mechanism": "fault_driver"})
            return True
        return False

    # -- generator --------------------------------------------------------
    def _iterate(self, rows: tuple[ChunkRow, ...], generation: int,
                 request_id: str, cancel_ev: threading.Event,
                 flush_ev: threading.Event, token, *, text: str, lang: str,
                 params: SynthParams) -> Iterator[AudioChunk]:
        with self._lock:
            self._started_generations.add(generation)
        total_frames = sum(r.frames for r in rows if not r.is_error)
        emitted = 0
        index = -1
        pending: AudioChunk | None = None
        try:
            self._emit(EV_START, generation=generation, request_id=request_id,
                       detail={"rows": len(rows),
                               "script_digest": self.scenario.script_digest(),
                               "capabilities": self.scenario.capabilities,
                               "text_chars": len(text), "lang": lang,
                               "params": params.digest()})
            for index, row in enumerate(rows):
                self._set_checkpoint(f"pre_row:{index}")
                if self._observe_control(generation, request_id, index,
                                         total_frames - emitted,
                                         cancel_ev, flush_ev, token):
                    return
                if row.gate is not None:
                    if not row.gate.wait(self._gate_timeout_s):
                        self._counters["gate_timeouts"] += 1
                        self._terminate(
                            generation, request_id, EV_ERROR, index=index,
                            reason="gate_timeout",
                            detail={"checkpoint": self._checkpoint,
                                    "discarded_frames":
                                        total_frames - emitted})
                        raise GenerationError(
                            f"gate at row {index} timed out")
                    self._set_checkpoint(f"post_gate:{index}")
                    if self._observe_control(generation, request_id, index,
                                             total_frames - emitted,
                                             cancel_ev, flush_ev, token):
                        return
                delay = float(row.delay_ms) + float(row.gap_ms)
                if delay > 0.0:
                    self.clock.sleep(delay)
                if row.gap_ms > 0.0:
                    self._emit(EV_GAP, generation=generation,
                               request_id=request_id, index=index,
                               reason="artificial_gap",
                               detail={"gap_ms": float(row.gap_ms)})
                self._set_checkpoint(f"post_delay:{index}")
                if self._observe_control(generation, request_id, index,
                                         total_frames - emitted,
                                         cancel_ev, flush_ev, token):
                    return
                if row.is_error:
                    self._counters["errors"] += 1
                    exc = (DecodeError(f"synthetic decode error at row {index}")
                           if row.error_kind == ERROR_DECODE
                           else GenerationError(
                               f"synthetic generation error at row {index}"))
                    self._terminate(
                        generation, request_id, EV_ERROR, index=index,
                        reason=str(row.error_kind),
                        detail={"error": type(exc).__name__,
                                "checkpoint": self._checkpoint,
                                "discarded_frames": total_frames - emitted})
                    raise exc
                final = (index == len(rows) - 1)
                chunk = AudioChunk(
                    pcm=pcm_for_range(emitted, row.frames),
                    sample_rate=int(self.scenario.sample_rate),
                    seq=int(index), seam=bool(row.fault == FAULT_REORDER),
                    final=bool(final and not row.fault),
                    synth_ms=int(float(row.delay_ms)))
                self._emit(EV_CHUNK, generation=generation,
                           request_id=request_id, index=index,
                           frames=row.frames, sample_offset=emitted,
                           detail={"delay_ms": delay,
                                   "fault": row.fault,
                                   "seq": int(chunk.seq),
                                   "first_sample": (float(chunk.pcm[0])
                                                    if chunk.frames else 0.0),
                                   "last_sample": (float(chunk.pcm[-1])
                                                   if chunk.frames else 0.0)})
                emitted += row.frames
                with self._lock:
                    self._delivered_frames = emitted
                    self._last_handoff = index
                    self._counters["chunks"] += 1
                    self._counters["frames"] += row.frames
                # Fault injections are deliberate contract violations, so the
                # consumer-side detector can be proven. The event log records
                # them; a clean scenario never emits them.
                if row.fault == FAULT_DROP:
                    with self._lock:
                        self._counters["drops"] += 1
                    continue
                if row.fault == FAULT_DUPLICATE:
                    with self._lock:
                        self._counters["duplicates"] += 1
                    yield chunk
                    yield chunk
                    continue
                if row.fault == FAULT_REORDER:
                    with self._lock:
                        self._counters["reorders"] += 1
                    if pending is None:
                        pending = chunk
                        continue
                    yield chunk
                    yield pending
                    pending = None
                else:
                    yield chunk
                    if pending is not None:
                        yield pending
                        pending = None
                self._set_checkpoint(f"post_yield:{index}")
                if self._observe_control(generation, request_id, index,
                                         total_frames - emitted,
                                         cancel_ev, flush_ev, token):
                    return
            if pending is not None:
                yield pending
            self._terminate(generation, request_id, EV_DONE, index=index,
                            reason="completed",
                            detail={"frames": emitted,
                                    "checkpoint": self._checkpoint})
        finally:
            with self._lock:
                if generation not in self._terminal:
                    self._counters["generator_closes"] += 1
                    self._emit(EV_CANCEL, generation=generation,
                               request_id=request_id, index=index,
                               reason="generator_closed",
                               detail={"checkpoint": self._checkpoint,
                                       "discarded_frames":
                                           total_frames - emitted})
                if self._generation == generation:
                    self._active = False
                    self._cancel_ev = None
                    self._flush_ev = None
                    self._set_checkpoint_locked("closed")

    # -- digests ----------------------------------------------------------
    def event_digest(self) -> str:
        payload = [ev.to_dict() for ev in self.events]
        blob = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(blob.encode("utf-8")).hexdigest()

    def digest(self) -> dict:
        return {"scenario": self.scenario.script_digest(),
                "events": self.event_digest()}
