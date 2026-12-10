"""M-07 ``core.metrics`` - StreamMetrics, T0-T9, privacy rules.

Contract: ``Documentation/REPORTS/STREAMING_ENGINE_CONTRACTS.md`` §M-07.

Absorbs ``phrase_timing`` (``wait_ms, asr_ms, mt_ms, gate_ms, first_ms,
tts_ms, total_ms``), ``TtsBackend.stats()`` and the SinkLedger timeline into
one per-request record. The existing fields stay valid: they are derived
from T-marks, never renamed.

Metric separation is a hard rule (SR-11, P-18, AGENTS.md):

* ``TTFA`` = T3 - T2 (TTS-internal mark) - never end-to-end latency;
* ``T6`` (device callback took samples) is never ``T7`` (audible start,
  loopback-confirmed only);
* ``T8`` is generation complete, ``T9`` playback complete - different events.

Privacy (CR-09): records contain ids, counters, enums and timestamps only.
Text, PCM, embeddings and reference paths never enter a metric record;
:func:`lint_record` enforces the key/value rule.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum
from typing import Mapping, Protocol


class Stage(IntEnum):
    """T0-T9 marks reused from the Stage 1 instrumentation (comparable).

    Ordering is the enum order; a mark may be missing (never estimated) but
    present marks must be non-decreasing in stage order.
    """

    T0 = 0  # full text for TTS received
    T1 = 1  # text preparation done (normalization, prompt)
    T2 = 2  # generation start (prefill done, first LM step)
    T3 = 3  # first audio frame/latent available
    T4 = 4  # first fragment decoded and ready
    T5 = 5  # fragment pushed to the playback queue
    T6 = 6  # device callback actually took samples
    T7 = 7  # audible start (loopback-confirmed only)
    T8 = 8  # generation complete
    T9 = 9  # playback complete


STAGE_ORDER: tuple[Stage, ...] = tuple(Stage)

STAGE_TITLES: dict[Stage, str] = {
    Stage.T0: "text_received",
    Stage.T1: "text_prepared",
    Stage.T2: "generation_start",
    Stage.T3: "first_frame",
    Stage.T4: "first_fragment",
    Stage.T5: "pushed",
    Stage.T6: "device_took",
    Stage.T7: "audible_start",
    Stage.T8: "generation_done",
    Stage.T9: "playback_done",
}

#: Keys that must never appear in a metric record (case-insensitive
#: substring match). The list is deliberately broader than today's fields.
FORBIDDEN_FIELD_TOKENS: tuple[str, ...] = (
    "text", "pcm", "audio_bytes", "waveform", "embedding", "reference",
    "transcript", "prompt", "voice_sample",
)

#: The only metric kinds allowed as values: numbers, bools, short enums/ids.
MAX_STRING_LEN = 64


@dataclass
class RequestMetrics:
    """One record per request (mutable while the request is alive)."""

    request_id: str
    op_id: str = ""
    seq: int = 0
    backend: str = ""
    lang: str = ""
    sink: str = ""
    priority: int = 0
    marks: dict[int, float] = field(default_factory=dict)
    conditioning_hit: bool = False
    conditioning_ms: int = 0
    gate_wait_ms: int = 0
    first_chunk_ms: int = 0
    first_audible_ms: int = 0
    synth_ms: int = 0
    audio_ms: int = 0
    buffered_ms: int = 0
    played_ms: int = 0
    underruns: int = 0
    dropped_ms: int = 0
    wasted_ms: int = 0
    cancelled_reason: str = ""
    outcome: str = ""
    error: str = ""
    finished_ts: float = 0.0
    violations: int = 0

    # ---------- marks ----------
    def mark(self, stage: Stage, ts: float) -> bool:
        """Record one T-mark. Write-once: a second mark is a violation."""
        key = int(stage)
        if key in self.marks:
            self.violations += 1
            return False
        self.marks[key] = float(ts)
        return True

    def ts(self, stage: Stage) -> float | None:
        return self.marks.get(int(stage))

    def ordered(self) -> bool:
        """True when present marks are non-decreasing in stage order."""
        last = None
        for stage in STAGE_ORDER:
            value = self.marks.get(int(stage))
            if value is None:
                continue
            if last is not None and value < last:
                return False
            last = value
        return True

    # ---------- derived ----------
    def _delta_ms(self, start: Stage, end: Stage) -> int | None:
        a, b = self.ts(start), self.ts(end)
        if a is None or b is None:
            return None
        return int(round((b - a) * 1000.0))

    def derive(self) -> dict:
        """Named intervals; ``None`` means NOT MEASURED (never estimated)."""
        return {
            "ttfa_ms": self._delta_ms(Stage.T2, Stage.T3),
            "first_chunk_ms": self._delta_ms(Stage.T2, Stage.T4),
            "queue_delay_ms": self._delta_ms(Stage.T4, Stage.T5),
            "device_delay_ms": self._delta_ms(Stage.T5, Stage.T6),
            "route_ms": self._delta_ms(Stage.T6, Stage.T7),
            "playback_start_ms": self._delta_ms(Stage.T0, Stage.T7),
            "generation_ms": self._delta_ms(Stage.T2, Stage.T8),
            "playback_complete_ms": self._delta_ms(Stage.T0, Stage.T9),
            # Legacy phrase_timing aliases - same numbers, old names.
            "wait_ms": self._delta_ms(Stage.T0, Stage.T2),
            "first_ms": self._delta_ms(Stage.T0, Stage.T4),
            "tts_ms": self._delta_ms(Stage.T0, Stage.T8),
            "total_ms": self._delta_ms(Stage.T0, Stage.T9),
        }

    def as_record(self) -> dict:
        """Flat, privacy-bounded record for diagnostics.log / IPC."""
        record = {
            "request_id": self.request_id, "op_id": self.op_id,
            "seq": self.seq, "backend": self.backend, "lang": self.lang,
            "sink": self.sink, "priority": self.priority,
            "conditioning_hit": self.conditioning_hit,
            "conditioning_ms": self.conditioning_ms,
            "gate_wait_ms": self.gate_wait_ms,
            "first_chunk_ms": self.first_chunk_ms,
            "first_audible_ms": self.first_audible_ms,
            "synth_ms": self.synth_ms, "audio_ms": self.audio_ms,
            "buffered_ms": self.buffered_ms, "played_ms": self.played_ms,
            "underruns": self.underruns, "dropped_ms": self.dropped_ms,
            "wasted_ms": self.wasted_ms,
            "cancelled_reason": self.cancelled_reason,
            "outcome": self.outcome, "error": self.error[:120],
            "finished_ts": self.finished_ts,
            "violations": self.violations,
        }
        record.update({f"t{int(k)}": v for k, v in sorted(self.marks.items())})
        return record


class StreamMetrics(Protocol):
    """Registry of per-request records (engine host; no audio)."""

    def begin(self, request) -> RequestMetrics:
        ...

    def mark(self, request_id: str, stage: Stage, **fields) -> None:
        ...

    def end(self, request_id: str, outcome: str, reason: str = "") -> None:
        ...

    def recent(self, seconds: float = 300) -> list[RequestMetrics]:
        ...

    def snapshot(self) -> dict:
        ...


def lint_record(record: Mapping[str, object]) -> tuple[bool, str]:
    """Enforce the privacy rule on one flat record.

    Returns ``(ok, reason)``. A forbidden token in a key, a non-primitive
    value, or an over-long string is a violation - the record is rejected,
    not silently truncated.
    """
    if not isinstance(record, Mapping):
        return False, "not_a_mapping"
    for key, value in record.items():
        name = str(key).lower()
        for token in FORBIDDEN_FIELD_TOKENS:
            if token in name:
                return False, f"forbidden_field:{key}"
        if isinstance(value, bool):
            continue
        if isinstance(value, (int, float)):
            continue
        if value is None:
            continue
        if isinstance(value, str):
            if len(value) > MAX_STRING_LEN:
                return False, f"string_too_long:{key}"
            continue
        return False, f"non_primitive:{key}"
    return True, ""


def all_marks(metrics: RequestMetrics) -> dict[int, float]:
    return dict(metrics.marks)


__all__ = [
    "Stage", "STAGE_ORDER", "STAGE_TITLES", "FORBIDDEN_FIELD_TOKENS",
    "RequestMetrics", "StreamMetrics", "lint_record", "all_marks",
]
