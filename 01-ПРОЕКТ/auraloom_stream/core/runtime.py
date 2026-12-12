"""Executable prototype of the Auraloom Streaming Engine core (numpy-only).

This is the concrete counterpart of the frozen contracts in
``auraloom_stream.core``: a bounded PCM buffer, a sink playback controller,
a metrics collector and a two-session engine that runs the outgoing
(RU->ES) and incoming (ES->RU) pipelines independently.

It is deliberately model-free and device-free:

* ASR/MT/TTS are injected adapters (``adapters.py``);
* the device callback is represented by :meth:`SinkPlayback.pump`, so the
  same code is deterministic in tests and can be driven by PortAudio in the
  engine host later;
* no torch, no PySide6, no sounddevice import - the GUI host may import it
  and the engine host may run it.

Production integration is behind ``AURALOOM_STREAMING_ENGINE``: the engine
host (``tools/streaming_host.py``) submits real segments and consumes chunks
through the existing IPC event emitters, and the old engine remains the
fallback. The GUI host never imports torch.
"""

from __future__ import annotations

import os
import threading
import time
from collections import OrderedDict, deque
from dataclasses import dataclass, field

import numpy as np

from .adapters import AdapterSet
from .buffer import (BufferLimits, BufferState, OverflowPolicy, PushOutcome,
                     PushReason, ReadResult, capacity_frames, buffer_state)
from .cancellation import CancelReason
from .errors import RequestCancelled, StreamError
from .metrics import RequestMetrics, Stage, lint_record
from .session import Direction, Segment, SessionIds, StreamSession
from .types import (AudioChunk, EMPTY_PARAMS, Sink, frames_to_ms,
                    sanitize_pcm)


class RoutingViolation(StreamError):
    """A direction tried to write to a sink it must never reach."""

    reason_code = "routing_violation"


def streaming_engine_enabled(environ: dict | None = None) -> bool:
    """Feature flag: the new engine is opt-in until owner acceptance.

    The old engine is the fallback; nothing is replaced by this flag in the
    product yet (integration is a later, gated step).
    """
    value = (environ if environ is not None else os.environ).get(
        "AURALOOM_STREAMING_ENGINE", "")
    return str(value).strip().lower() in ("1", "true", "yes", "on")


# ---------------------------------------------------------------------------
# Bounded PCM buffer (concrete AudioChunkBuffer)
# ---------------------------------------------------------------------------


@dataclass
class _Entry:
    request_id: str
    offset: int
    pcm: np.ndarray


class MemoryPcmBuffer:
    """One bounded queue per sink, owned by one playback owner.

    Mirrors ``app/audio_queue.BoundedPcmQueue`` semantics plus the contract
    invariants: time/element/age bounds, drop-oldest for capture, blocking
    (outside the callback) for TTS, immediate reject for control, per-request
    played offsets and cancellation floors.
    """

    def __init__(self, sink: Sink, limits: BufferLimits | None = None,
                 sample_rate: int = 48000) -> None:
        self.sink = Sink(sink)
        self.limits = limits or BufferLimits()
        self.sample_rate = int(sample_rate)
        self._lock = threading.Lock()
        self._cond = threading.Condition(self._lock)
        self._entries: deque[_Entry] = deque()
        self._pending = 0
        self._played_total = 0
        self._pushed: dict[str, int] = {}
        self._played: dict[str, int] = {}
        self._pending_rid: dict[str, int] = {}
        self._floor: dict[str, int] = {}
        self._ended: set[str] = set()
        self._cancelled: set[str] = set()
        self._live: set[str] = set()
        self._dropped_frames = 0
        self._dropped_items = 0
        self._discarded_frames = 0
        # Bounded memory: per-request maps are retired after the request is
        # fully played/cancelled. Ids are never reused by the product, so a
        # bounded LRU of retired ids is enough to reject late chunks.
        self._retired: "OrderedDict[str, None]" = OrderedDict()
        self.max_retired = 512
        self._underruns = 0
        self._starved = 0
        self._callbacks = 0
        self._closed = False

    # ---------- producer ----------
    def push(self, chunk: AudioChunk, request_id: str, *,
             policy: OverflowPolicy = OverflowPolicy.TTS,
             wait_sec: float = 0.0, token=None) -> PushOutcome:
        pcm = chunk.pcm
        frames = int(pcm.size)
        rid = str(request_id)
        waited = 0.0
        with self._cond:
            self._prune_locked()
            if self._closed:
                return PushOutcome(False, PushReason.CLOSED)
            offset = self._pushed.get(rid, 0)
            if (rid in self._cancelled or rid in self._retired
                    or offset < self._floor.get(rid, 0)):
                return PushOutcome(False, PushReason.STALE)
            cap = capacity_frames(self.limits, self.sample_rate)
            if frames > cap:
                return PushOutcome(False, PushReason.TOO_LARGE)
            dropped: list[tuple[str, int]] = []
            if self._pending + frames > cap:
                if policy is OverflowPolicy.CAPTURED:
                    dropped = self._drop_oldest_locked(
                        max(0, self._pending - (cap - frames)))
                    if self._pending + frames > cap:
                        return PushOutcome(False, PushReason.FULL)
                elif policy is OverflowPolicy.TTS:
                    deadline = time.monotonic() + max(0.0, float(wait_sec))
                    while self._pending + frames > cap:
                        if token is not None and token.is_set():
                            return PushOutcome(False, PushReason.CANCELLED)
                        remaining = deadline - time.monotonic()
                        if remaining <= 0:
                            return PushOutcome(False,
                                               PushReason.BACKPRESSURE_TIMEOUT,
                                               tuple(dropped), waited)
                        started = time.monotonic()
                        self._cond.wait(min(remaining, 0.05))
                        waited += (time.monotonic() - started) * 1000.0
                else:
                    return PushOutcome(False, PushReason.FULL)
            self._entries.append(_Entry(rid, offset, pcm))
            self._pushed[rid] = offset + frames
            self._pending_rid[rid] = self._pending_rid.get(rid, 0) + frames
            self._pending += frames
            self._live.add(rid)
            self._cond.notify_all()
            return PushOutcome(True, PushReason.OK, tuple(dropped), waited)

    def _drop_oldest_locked(self, need: int) -> list[tuple[str, int]]:
        dropped: list[tuple[str, int]] = []
        while self._pending > need and self._entries:
            entry = self._entries.popleft()
            frames = int(entry.pcm.size)
            self._pending -= frames
            self._pending_rid[entry.request_id] = max(
                0, self._pending_rid.get(entry.request_id, 0) - frames)
            self._dropped_frames += frames
            self._dropped_items += 1
            dropped.append((entry.request_id, frames))
        return dropped

    def _remember_retired_locked(self, rid: str) -> None:
        """Mark a request as finished; its maps are dropped by the LRU bound."""
        if rid not in self._retired:
            self._retired[rid] = None

    def _prune_locked(self) -> None:
        """Keep per-request state bounded (ids are never reused in product)."""
        while len(self._retired) > self.max_retired:
            old, _ = self._retired.popitem(last=False)
            for table in (self._pushed, self._played, self._pending_rid,
                          self._floor):
                table.pop(old, None)
            self._ended.discard(old)
            self._cancelled.discard(old)
            self._live.discard(old)

    def end_of_request(self, request_id: str) -> None:
        rid = str(request_id)
        with self._cond:
            self._ended.add(rid)
            if self._pending_rid.get(rid, 0) <= 0:
                self._live.discard(rid)
                self._remember_retired_locked(rid)
            self._prune_locked()
            self._cond.notify_all()

    # ---------- consumer (device callback) ----------
    def read(self, frames: int, out: np.ndarray) -> ReadResult:
        frames = max(0, int(frames))
        if not isinstance(out, np.ndarray) or out.size < frames:
            raise ValueError("out must hold at least `frames` samples")
        spans: "OrderedDict[str, int]" = OrderedDict()
        with self._lock:
            self._callbacks += 1
            took = 0
            while took < frames and self._entries:
                entry = self._entries[0]
                n = min(frames - took, int(entry.pcm.size))
                out[took:took + n] = entry.pcm[:n]
                spans[entry.request_id] = spans.get(entry.request_id, 0) + n
                self._played[entry.request_id] = (
                    self._played.get(entry.request_id, 0) + n)
                self._pending_rid[entry.request_id] = max(
                    0, self._pending_rid.get(entry.request_id, 0) - n)
                took += n
                if n == int(entry.pcm.size):
                    self._entries.popleft()
                else:
                    self._entries[0] = _Entry(entry.request_id,
                                             entry.offset + n,
                                             entry.pcm[n:])
                if (self._pending_rid.get(entry.request_id, 0) == 0
                        and entry.request_id in self._ended):
                    self._live.discard(entry.request_id)
                    self._remember_retired_locked(entry.request_id)
            if took < frames:
                out[took:frames] = 0.0
            self._pending -= took
            self._played_total += took
            silence = frames - took
            underrun = False
            if silence and self._live:
                # A starved callback while a request is still live is a real
                # underrun; an idle callback after everything ended is not.
                if any(rid not in self._ended for rid in self._live):
                    underrun = True
                    self._underruns += 1
                    self._starved += silence
            state = self._state_locked()
            self._cond.notify_all()
            return ReadResult(frames=took, silence_frames=silence,
                              underrun=underrun, spans=tuple(spans.items()),
                              state=state)

    # ---------- control ----------
    def cancel_request(self, request_id: str, reason: str = "") -> int:
        rid = str(request_id)
        with self._cond:
            self._cancelled.add(rid)
            self._floor[rid] = self._played.get(rid, 0)
            removed = 0
            kept: deque[_Entry] = deque()
            for entry in self._entries:
                if entry.request_id == rid:
                    removed += int(entry.pcm.size)
                else:
                    kept.append(entry)
            self._entries = kept
            self._pending -= removed
            self._pending_rid[rid] = 0
            self._discarded_frames += removed
            self._live.discard(rid)
            self._remember_retired_locked(rid)
            self._prune_locked()
            self._cond.notify_all()
            return removed

    def clear(self, request_id: str | None = None) -> int:
        rid = None if request_id is None else str(request_id)
        with self._cond:
            removed = 0
            kept: deque[_Entry] = deque()
            for entry in self._entries:
                if rid is None or entry.request_id == rid:
                    removed += int(entry.pcm.size)
                    self._pending_rid[entry.request_id] = max(
                        0, self._pending_rid.get(entry.request_id, 0)
                        - int(entry.pcm.size))
                    if self._pending_rid[entry.request_id] == 0:
                        self._live.discard(entry.request_id)
                else:
                    kept.append(entry)
            self._entries = kept
            self._pending -= removed
            self._discarded_frames += removed
            if rid is not None and self._pending_rid.get(rid, 0) == 0:
                self._remember_retired_locked(rid)
            self._prune_locked()
            self._cond.notify_all()
            return removed

    def close(self) -> None:
        with self._cond:
            self._closed = True
            self._cond.notify_all()

    # ---------- views ----------
    def pending_ms(self) -> float:
        with self._lock:
            return frames_to_ms(self._pending, self.sample_rate)

    def played_ms(self) -> int:
        with self._lock:
            return int(round(frames_to_ms(self._played_total,
                                          self.sample_rate)))

    def underruns(self) -> int:
        with self._lock:
            return self._underruns

    def state(self) -> BufferState:
        with self._lock:
            return self._state_locked()

    def _state_locked(self) -> BufferState:
        if self._closed:
            return BufferState.CLOSED
        ended = bool(self._live) and all(r in self._ended
                                        for r in self._live)
        return buffer_state(self._pending, self.limits, self.sample_rate,
                            active=bool(self._live), ended=ended,
                            starving=self._underruns > 0)

    def request_ids(self) -> tuple[str, ...]:
        """Ids currently queued (routing assertions; ids are privacy-safe)."""
        with self._lock:
            return tuple(dict.fromkeys(e.request_id for e in self._entries))

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "sink": self.sink.value,
                "state": self._state_locked().value,
                "pending_frames": self._pending,
                "pending_ms": round(frames_to_ms(self._pending,
                                                 self.sample_rate), 1),
                "played_frames": self._played_total,
                "played_ms": int(round(frames_to_ms(self._played_total,
                                                    self.sample_rate))),
                "pushed_frames": sum(self._pushed.values()),
                "discarded_frames": self._discarded_frames,
                "tracked_requests": len(self._pushed),
                "underruns": self._underruns,
                "starved_frames": self._starved,
                "dropped_frames": self._dropped_frames,
                "dropped_items": self._dropped_items,
                "callbacks": self._callbacks,
                "live_requests": len(self._live),
            }


# ---------------------------------------------------------------------------
# Playback controller (one owner per sink)
# ---------------------------------------------------------------------------


class SinkPlayback:
    """One sink's playback owner; ``pump`` stands in for the device callback."""

    def __init__(self, sink: Sink, buffer: MemoryPcmBuffer,
                 block_frames: int = 1024) -> None:
        self.sink = sink
        self.buffer = buffer
        self.block_frames = max(1, int(block_frames))
        self._running = False
        self.blocks = 0
        self.frames_taken = 0
        self.underruns = 0
        self.last_block: np.ndarray | None = None

    @property
    def running(self) -> bool:
        return self._running

    def start(self) -> None:
        self._running = True

    def stop(self) -> None:
        self._running = False
        self.buffer.close()

    def pump(self, frames: int | None = None) -> ReadResult:
        """One device callback: pull a block, attribute spans, count gaps."""
        n = int(frames or self.block_frames)
        out = np.zeros(n, dtype=np.float32)
        if not self._running:
            return ReadResult(0, n, False, (), self.buffer.state())
        result = self.buffer.read(n, out)
        self.last_block = out if result.frames else None
        self.blocks += 1
        self.frames_taken += int(result.frames)
        self.underruns += int(result.underrun)
        return result

    def snapshot(self) -> dict:
        return {"sink": self.sink.value, "running": self._running,
                "blocks": self.blocks, "frames_taken": self.frames_taken,
                "underruns": self.underruns,
                "buffer": self.buffer.snapshot()}


class PlaybackController:
    """Owns exactly one buffer and one playback owner per sink."""

    def __init__(self, sample_rate: int = 48000,
                 limits: BufferLimits | None = None) -> None:
        self.sample_rate = int(sample_rate)
        self._buffers = {sink: MemoryPcmBuffer(sink, limits, sample_rate)
                         for sink in Sink}
        self._players = {sink: SinkPlayback(sink, self._buffers[sink])
                         for sink in Sink}
        self._owners: dict[Sink, str] = {}
        self._lock = threading.Lock()

    def buffer(self, sink: Sink) -> MemoryPcmBuffer:
        return self._buffers[Sink(sink)]

    def player(self, sink: Sink) -> SinkPlayback:
        return self._players[Sink(sink)]

    def claim(self, sink: Sink, owner: str) -> None:
        with self._lock:
            current = self._owners.get(sink)
            if current is not None and current != owner:
                raise RoutingViolation(
                    f"{sink.value} already owned by {current}")
            self._owners[sink] = str(owner)

    def start_all(self) -> None:
        for player in self._players.values():
            player.start()

    def stop_all(self) -> None:
        for player in self._players.values():
            player.stop()

    def pump_all(self, frames: int | None = None) -> dict[str, int]:
        taken = {}
        for sink, player in self._players.items():
            result = player.pump(frames)
            taken[sink.value] = int(result.frames)
        return taken

    def push(self, sink: Sink, chunk: AudioChunk, request_id: str,
             policy: OverflowPolicy = OverflowPolicy.TTS,
             wait_sec: float = 0.0, token=None) -> PushOutcome:
        return self._buffers[Sink(sink)].push(
            chunk, request_id, policy=policy, wait_sec=wait_sec, token=token)

    def end_of_request(self, sink: Sink, request_id: str) -> None:
        self._buffers[Sink(sink)].end_of_request(request_id)

    def cancel_request(self, request_id: str) -> int:
        return sum(self._buffers[s].cancel_request(request_id) for s in Sink)

    def snapshot(self) -> dict:
        return {"sample_rate": self.sample_rate,
                "players": {s.value: p.snapshot()
                            for s, p in self._players.items()}}


# ---------------------------------------------------------------------------
# Metrics
# ---------------------------------------------------------------------------


class MetricsCollector:
    """Bounded per-request records using the frozen T0-T9 vocabulary."""

    def __init__(self, max_records: int = 512) -> None:
        self._lock = threading.Lock()
        self._max = max(1, int(max_records))
        self._live: dict[str, RequestMetrics] = {}
        self._finished: deque[RequestMetrics] = deque(maxlen=self._max)
        self._clock = time.monotonic

    def begin(self, request_id: str, *, op_id: str = "", seq: int = 0,
              sink: str = "", lang: str = "") -> RequestMetrics:
        record = RequestMetrics(request_id=str(request_id), op_id=op_id,
                                seq=int(seq), sink=sink, lang=lang)
        record.mark(Stage.T0, self._clock())
        with self._lock:
            self._live[record.request_id] = record
        return record

    def mark(self, request_id: str, stage: Stage) -> None:
        with self._lock:
            record = self._live.get(str(request_id))
            if record is not None:
                record.mark(stage, self._clock())

    def end(self, request_id: str, outcome: str, reason: str = "") -> None:
        with self._lock:
            record = self._live.pop(str(request_id), None)
            if record is None:
                return
            record.outcome = str(outcome)
            record.cancelled_reason = str(reason)
            record.finished_ts = self._clock()
            if record.ts(Stage.T8) is None:
                record.mark(Stage.T8, self._clock())
            self._finished.append(record)

    def recent(self, seconds: float = 300.0) -> list[RequestMetrics]:
        with self._lock:
            cutoff = self._clock() - max(0.0, float(seconds))
            return [r for r in self._finished if r.finished_ts >= cutoff]

    def snapshot(self) -> dict:
        records = [r.as_record() for r in self.recent()]
        violations = sum(1 for r in records if not lint_record(r)[0])
        return {"finished": len(records), "privacy_violations": violations,
                "records": records[-8:]}


# ---------------------------------------------------------------------------
# Engine config and core
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class EngineConfig:
    """Product wiring of the two directions (all values explicit)."""

    outgoing_langs: tuple[str, str] = ("ru", "es")
    incoming_langs: tuple[str, str] = ("es", "ru")
    outgoing_sinks: tuple[Sink, ...] = (Sink.CABLE,)
    incoming_sinks: tuple[Sink, ...] = (Sink.MONITOR,)
    sample_rate: int = 48000
    queue_capacity: int = 8
    context_size: int = 4
    limits: BufferLimits = field(default_factory=BufferLimits)

    def __post_init__(self) -> None:
        for direction, sinks in ((Direction.OUTGOING, self.outgoing_sinks),
                                 (Direction.INCOMING, self.incoming_sinks)):
            if not sinks:
                raise ValueError(f"{direction.value} needs a sink")
            for sink in sinks:
                if not direction.can_reach(sink):
                    raise ValueError(
                        f"{direction.value} must never reach {sink.value}")

    def langs_for(self, direction: Direction) -> tuple[str, str]:
        return (self.outgoing_langs if direction is Direction.OUTGOING
                else self.incoming_langs)

    def sinks_for(self, direction: Direction) -> tuple[Sink, ...]:
        return (self.outgoing_sinks if direction is Direction.OUTGOING
                else self.incoming_sinks)


class StreamingEngineCore:
    """Two independent sessions sharing adapters and sinks, never state.

    What is shared (and locked): the adapter set and the sink playback
    owners. What is NOT shared: session id, queue, state, segment sequence,
    cancel token, MT context, stats. A slow outgoing synthesis cannot delay
    an incoming phrase and cancelling one direction cannot cancel the other.
    """

    def __init__(self, adapters: AdapterSet, config: EngineConfig | None = None,
                 clock=time.monotonic, *,
                 chunk_consumer=None, request_observer=None) -> None:
        self.config = config or EngineConfig()
        self._clock = clock
        self._lock = threading.RLock()
        self._adapters = adapters
        self._adapter_epoch = 1
        # Product integration hooks: when a consumer is set the engine does
        # not own a second playback path - it hands chunks to the existing
        # product sinks (no duplicate audio ownership).
        self._chunk_consumer = chunk_consumer
        self._request_observer = request_observer
        self.ids = SessionIds()
        self.sessions: dict[Direction, StreamSession] = {}
        for direction in Direction:
            source_lang, target_lang = self.config.langs_for(direction)
            self.sessions[direction] = StreamSession(
                direction, self.ids.next(direction),
                source_lang=source_lang, target_lang=target_lang,
                queue_capacity=self.config.queue_capacity,
                context_size=self.config.context_size, clock=clock)
        self.playback = PlaybackController(self.config.sample_rate,
                                           self.config.limits)
        for direction in Direction:
            self.playback.claim(self.config.sinks_for(direction)[0],
                                f"session:{direction.value}")
        self.metrics = MetricsCollector()
        self._threads: dict[Direction, threading.Thread] = {}
        self._stop = threading.Event()
        self._started = False
        self._errors: deque[str] = deque(maxlen=32)

    # ---------- adapters ----------
    def set_adapters(self, adapters: AdapterSet) -> int:
        """Swap ASR/MT/TTS for subsequent segments; in-flight keeps its set."""
        if not isinstance(adapters, AdapterSet):
            raise TypeError("adapters must be an AdapterSet")
        with self._lock:
            self._adapters = adapters
            self._adapter_epoch += 1
            return self._adapter_epoch

    def adapters(self) -> AdapterSet:
        with self._lock:
            return self._adapters

    # ---------- ingress ----------
    def submit(self, direction: Direction, pcm, sample_rate: int, *,
               partial: bool = False, final: bool = True,
               op_id: str = "", phrase: int | None = None) -> Segment | None:
        """Queue one captured segment; returns it or ``None`` if rejected."""
        session = self.sessions[Direction(direction)]
        data = sanitize_pcm(pcm)
        seq = session.next_seq()
        segment = Segment(pcm=data, sample_rate=int(sample_rate), seq=seq,
                          partial=bool(partial), final=bool(final),
                          op_id=op_id or f"{session.session_id}-s{seq}",
                          captured_ts=self._clock(), phrase=phrase)
        return segment if session.submit(segment) else None

    def submit_text(self, direction: Direction, text: str, *,
                    op_id: str = "", phrase: int | None = None,
                    sample_rate: int | None = None) -> Segment | None:
        """Queue a text-originated request (incoming translation -> TTS).

        ASR/MT are skipped by the session worker; the text is already in the
        session's target language. This is not a second pipeline - it is the
        same session, queue, cancellation and telemetry with a text source.
        """
        if not str(text or "").strip():
            return None
        session = self.sessions[Direction(direction)]
        seq = session.next_seq()
        segment = Segment(
            pcm=np.zeros(0, dtype=np.float32),
            sample_rate=int(sample_rate or self.config.sample_rate), seq=seq,
            op_id=op_id or f"{session.session_id}-s{seq}",
            captured_ts=self._clock(), phrase=phrase, text=str(text))
        return segment if session.submit(segment) else None

    # ---------- routing invariants ----------
    def assert_route(self, direction: Direction, sink: Sink) -> None:
        """Physical routing rule: a direction may only use its own sinks."""
        direction = Direction(direction)
        sink = Sink(sink)
        if not direction.can_reach(sink):
            raise RoutingViolation(
                f"{direction.value} must never reach {sink.value}")

    def assert_capture_route(self, direction: Direction, sink: Sink) -> None:
        """Capture routing: additionally gates the raw mic during translation."""
        direction = Direction(direction)
        sink = Sink(sink)
        self.assert_route(direction, sink)
        if (direction is Direction.OUTGOING and sink is Sink.CABLE
                and not self.mic_to_cable_allowed()):
            raise RoutingViolation(
                "microphone must not reach the game cable while the "
                "outgoing translation is active")

    def mic_to_cable_allowed(self) -> bool:
        """Capture gate: the raw Russian mic is muted during translation.

        Busy means: a final segment queued or a request in flight in the
        outgoing session (ASR/MT/TTS) or translated audio still queued at
        the cable. The incoming session does not influence it.
        """
        if self.sessions[Direction.OUTGOING].busy:
            return False
        cable = self.playback.buffer(Sink.CABLE)
        return cable.pending_ms() <= 0.0

    def cable_request_ids(self) -> tuple[str, ...]:
        return self.playback.buffer(Sink.CABLE).request_ids()

    # ---------- processing ----------
    def process_one(self, direction: Direction,
                    timeout: float = 0.0) -> bool:
        """Pull and process one segment in the caller thread."""
        session = self.sessions[Direction(direction)]
        segment = session.next_segment(timeout)
        if segment is None:
            return False
        self._process(session, segment)
        return True

    def _process(self, session: StreamSession, segment: Segment) -> None:
        adapters = self.adapters()
        request_id = segment.op_id or f"{session.session_id}-s{segment.seq}"
        primary = self.config.sinks_for(session.direction)[0]
        token = session.begin_request(request_id, sink=primary)
        record = self.metrics.begin(request_id, op_id=request_id,
                                   seq=segment.seq, sink=primary.value,
                                   lang=session.target_lang)
        outcome, reason = "done", ""
        try:
            if token.is_set():
                raise RequestCancelled(token.reason or CancelReason.STOPPED)
            t0 = self._clock()
            session.stats.queue_wait_ms_last = int(
                max(0.0, t0 - segment.captured_ts) * 1000
                if segment.captured_ts else 0)
            if segment.is_text:
                # Text-originated request: ASR/MT already happened upstream
                # (the incoming translation). Same session, same queue,
                # cancellation, telemetry and sinks - not a second pipeline.
                asr_text = segment.text
                self.metrics.mark(request_id, Stage.T1)
            else:
                asr = adapters.asr.transcribe(
                    segment.pcm, segment.sample_rate,
                    None if session.source_lang in ("", "auto")
                    else session.source_lang,
                    segment.partial, token)
                session.stats.asr_ms_last = int((self._clock() - t0) * 1000)
                self.metrics.mark(request_id, Stage.T1)
                if token.is_set():
                    raise RequestCancelled(token.reason or CancelReason.STOPPED)
                if not asr.ok:
                    session.stats.empty_asr += 1
                    outcome, reason = "failed", (asr.reason or "empty_asr")
                    return
                if adapters.echo is not None and adapters.echo.is_own_voice(
                        asr.text):
                    session.stats.echo_skipped += 1
                    outcome, reason = "cancelled", "own_voice"
                    return
                asr_text = asr.text
            context = session.context()
            t1 = self._clock()
            if segment.is_text:
                translation = segment.text
            else:
                translation = adapters.mt.translate(
                    asr_text, session.source_lang,
                    session.target_lang, context, token)
            session.stats.mt_ms_last = int((self._clock() - t1) * 1000)
            if token.is_set():
                raise RequestCancelled(token.reason or CancelReason.STOPPED)
            if not (translation or "").strip():
                session.stats.mt_empty += 1
                outcome, reason = "failed", "empty_mt"
                return
            session.remember(asr_text)
            t2 = self._clock()
            self.metrics.mark(request_id, Stage.T2)
            first = True
            pushed = False
            for chunk in adapters.tts.stream(translation,
                                            session.target_lang,
                                            EMPTY_PARAMS, token):
                if token.is_set():
                    raise RequestCancelled(token.reason
                                           or CancelReason.STOPPED)
                if first:
                    # First audio frame and first decoded fragment are the
                    # same event for a chunk-producing adapter.
                    self.metrics.mark(request_id, Stage.T3)
                    self.metrics.mark(request_id, Stage.T4)
                    first = False
                if self._play(session, request_id, chunk, token):
                    if not pushed:
                        self.metrics.mark(request_id, Stage.T5)
                        pushed = True
                session.stats.tts_chunks += 1
                session.stats.audio_frames += int(chunk.frames)
            session.stats.tts_ms_last = int((self._clock() - t2) * 1000)
            for sink in self.config.sinks_for(session.direction):
                self.playback.end_of_request(sink, request_id)
            latency_ms = int(
                (self._clock() - segment.captured_ts) * 1000
                if segment.captured_ts else (self._clock() - t0) * 1000)
            session.stats.latency_ms_last = latency_ms
            session.stats.latency_ms_max = max(session.stats.latency_ms_max,
                                               latency_ms)
        except RequestCancelled as exc:
            session.stats.cancelled += 1
            outcome, reason = "cancelled", str(exc.reason_code)
        except Exception as exc:  # noqa: BLE001 - a phrase error never kills
            session.stats.errors += 1
            message = f"{type(exc).__name__}: {exc}"
            self._errors.append(message[:300])
            outcome, reason = "failed", type(exc).__name__
        finally:
            session.finish_request(request_id,
                                   ok=(outcome in ("done", "cancelled")))
            session.stats.processed += 1
            self.metrics.end(request_id, outcome, reason)
            if self._request_observer is not None:
                try:
                    self._request_observer(session.direction, request_id,
                                           outcome, reason)
                except Exception as exc:  # noqa: BLE001 - telemetry never kills
                    self._errors.append(
                        f"observer: {type(exc).__name__}: {exc}"[:300])

    def _play(self, session: StreamSession, request_id: str,
              chunk: AudioChunk, token) -> bool:
        if self._chunk_consumer is not None:
            # The product already owns playback; hand the chunk over instead
            # of creating a second audio owner.
            try:
                return bool(self._chunk_consumer(
                    session.direction, request_id, chunk, token))
            except Exception as exc:  # noqa: BLE001
                session.stats.errors += 1
                self._errors.append(
                    f"consumer: {type(exc).__name__}: {exc}"[:300])
                raise
        accepted = False
        for sink in self.config.sinks_for(session.direction):
            self.assert_route(session.direction, sink)
            outcome = self.playback.push(sink, chunk, request_id,
                                         policy=OverflowPolicy.TTS,
                                         wait_sec=0.5, token=token)
            if outcome.accepted:
                accepted = True
                self.playback.player(sink).start()
            elif outcome.reason is PushReason.BACKPRESSURE_TIMEOUT:
                session.stats.errors += 1
        return accepted

    # ---------- cancellation ----------
    def cancel(self, direction: Direction,
               request_id: str | None = None,
               reason: CancelReason = CancelReason.STOPPED) -> int:
        """Cancel one direction (optionally one request) only.

        The other direction's token, queue and in-flight request are never
        touched. Cancelling a direction also discards its unplayed audio at
        its sinks.
        """
        session = self.sessions[Direction(direction)]
        if request_id:
            cancelled = int(session.cancellation.cancel(request_id, reason))
            self.playback.cancel_request(request_id)
            return cancelled
        inflight = session.inflight_ids()
        discarded = session.cancel(reason)
        for rid in inflight:
            self.playback.cancel_request(rid)
        return discarded

    # ---------- lifecycle ----------
    def start(self) -> bool:
        if self._started:
            return False
        self._started = True
        self._stop.clear()
        self.playback.start_all()
        for direction in Direction:
            thread = threading.Thread(
                target=self._worker, args=(direction,),
                name=f"auraloom-stream-{direction.value}", daemon=True)
            self._threads[direction] = thread
            thread.start()
        return True

    def _worker(self, direction: Direction) -> None:
        session = self.sessions[direction]
        while not self._stop.is_set():
            segment = session.next_segment(0.1)
            if segment is None:
                continue
            self._process(session, segment)

    def stop(self, timeout: float = 5.0) -> list[str]:
        """Close both sessions and join both workers; returns stuck names."""
        self._stop.set()
        for session in self.sessions.values():
            session.close()
        deadline = time.monotonic() + max(0.0, timeout)
        stuck: list[str] = []
        for direction, thread in self._threads.items():
            remaining = max(0.0, deadline - time.monotonic())
            thread.join(remaining)
            if thread.is_alive():
                stuck.append(direction.value)
        self._threads.clear()
        self.playback.stop_all()
        self._started = False
        return stuck

    def pump(self, frames: int | None = None) -> dict[str, int]:
        return self.playback.pump_all(frames)

    # ---------- telemetry ----------
    def snapshot(self) -> dict:
        with self._lock:
            epoch = self._adapter_epoch
        return {
            "running": self._started and not self._stop.is_set(),
            "adapter_epoch": epoch,
            "playback_owner": ("product" if self._chunk_consumer is not None
                               else "engine"),
            "ids": self.ids.snapshot(),
            "sessions": {d.value: s.snapshot()
                         for d, s in self.sessions.items()},
            "playback": self.playback.snapshot(),
            "metrics": self.metrics.snapshot(),
            "errors": list(self._errors),
        }


__all__ = [
    "RoutingViolation", "streaming_engine_enabled", "MemoryPcmBuffer",
    "SinkPlayback", "PlaybackController", "MetricsCollector", "EngineConfig",
    "StreamingEngineCore",
]
