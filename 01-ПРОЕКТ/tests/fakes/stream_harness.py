"""In-memory consumer harness for FakeTTSBackend (L2).

The harness is test infrastructure, not production code. It models the parts
of the playback path that L2 must exercise without an audio device:

* ``ChunkBuffer`` - bounded PCM queue with explicit overflow policies:
  ``TTS`` never drops ready synthesized audio (pushes are rejected when full -
  the producer must back off), ``CAPTURED`` evicts the oldest chunk and
  accounts the loss (audio-callback policy), ``CONTROL`` rejects when full.
* ``PlaybackSink`` - device-callback stand-in: fixed callback size, underrun /
  partial-underrun / tail / idle taxonomy, and a single terminal lifecycle
  (``completed`` / ``cancelled`` / ``failed``) that can only be reached once.
  Its played-frame counter is the ``SinkLedger`` fact source of this harness.
* ``AckTracker`` - the *only* ACK producer: it derives registered / buffered /
  consumed events from the sink facts and feeds them through B's
  ``AckOrdering``. ``consumed`` means the callback took frames (T6), never
  that they were heard (T7).
* ``drive()`` - deterministic interleaving of producer pulls and consumer
  callbacks on the Fake's virtual clock. No threads, no sleeps, no device.

Every chunk is a real ``AudioChunk`` and keeps its ``seq`` / sample offset, so
a test can prove that delivered audio is exactly the expected slice - even
when a capture-policy buffer drops the oldest frames - and that duplicate,
lost or reordered chunks are detected instead of silently assembled.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from auraloom_stream.core.cancellation import CancelReason
from auraloom_stream.core.transport import AckOrdering
from fakes.fake_tts_backend import (
    EV_CANCEL,
    EV_DONE,
    EV_ERROR,
    EV_FLUSH,
    GenerationError,
)

# Overflow policies (mirror app/audio_queue.py semantics).
TTS = "tts"
CAPTURED = "captured"
CONTROL = "control"

# Push reasons.
OK = "ok"
OVERFLOW_DROPPED = "overflow_dropped"
BACKPRESSURE = "backpressure"
BUSY = "busy"
TOO_LARGE = "too_large"
EMPTY = "empty"


class ConsumerError(RuntimeError):
    """Injected failure in the consumer/callback path (test only)."""


@dataclass(frozen=True)
class PushOutcome:
    accepted: bool
    reason: str
    dropped_frames: int = 0


@dataclass
class ChunkAnomaly:
    """A contract violation observed while pulling the producer."""

    kind: str
    index: int
    seq: int
    sample_offset: int
    detail: str = ""


class ChunkValidator:
    """Detect duplicate / lost / reordered chunks by seq and offset.

    The Fake can inject these faults on purpose; the validator proves that the
    consumer notices instead of assembling corrupted audio.
    """

    def __init__(self) -> None:
        self.expected_seq = 0
        self.expected_offset = 0
        self.anomalies: list[ChunkAnomaly] = []
        self.seen_seqs: dict[int, int] = {}

    def check(self, chunk, index: int) -> ChunkAnomaly | None:
        seq = int(chunk.seq)
        offset = int(self.expected_offset)
        anomaly: ChunkAnomaly | None = None
        if seq in self.seen_seqs:
            anomaly = ChunkAnomaly("duplicate", index, seq, offset,
                                   f"seq already seen at chunk "
                                   f"{self.seen_seqs[seq]}")
        elif seq < self.expected_seq:
            anomaly = ChunkAnomaly("reordered", index, seq, offset,
                                   f"expected seq >= {self.expected_seq}")
        elif seq > self.expected_seq:
            anomaly = ChunkAnomaly("lost", index, seq, offset,
                                   f"expected seq {self.expected_seq}")
        self.seen_seqs[seq] = index
        self.expected_seq = max(self.expected_seq, seq + 1)
        self.expected_offset += int(chunk.frames)
        if anomaly is not None:
            self.anomalies.append(anomaly)
        return anomaly


class ChunkBuffer:
    """Bounded FIFO of PCM chunks with per-policy overflow behaviour."""

    def __init__(self, name: str = "playback_out", capacity_frames: int = 4800,
                 policy: str = TTS) -> None:
        if policy not in (TTS, CAPTURED, CONTROL):
            raise ValueError(f"unknown policy: {policy!r}")
        self.name = str(name)
        self._capacity = max(1, int(capacity_frames))
        self._policy = policy
        # item = [pcm, pos, request_id, start_offset, seq]
        self._items: list[list] = []
        self._frames = 0
        self.stats = {
            "pushed_frames": 0, "pushed_items": 0,
            "taken_frames": 0, "taken_items": 0,
            "dropped_frames": 0, "dropped_items": 0,
            "cleared_frames": 0, "rejected_pushes": 0,
            "overflow_events": 0, "backpressure_events": 0,
            "peak_frames": 0,
        }

    # -- state ------------------------------------------------------------
    @property
    def capacity_frames(self) -> int:
        return self._capacity

    @property
    def frames(self) -> int:
        return self._frames

    @property
    def empty(self) -> bool:
        return not self._items

    @property
    def full(self) -> bool:
        return self._frames >= self._capacity

    def items(self) -> int:
        return len(self._items)

    def snapshot(self) -> dict:
        data = {"name": self.name, "frames": self._frames,
                "items": len(self._items),
                "capacity_frames": self._capacity,
                "policy": self._policy,
                "usage": round(self._frames / float(self._capacity), 4)}
        data.update(self.stats)
        return data

    # -- producer ---------------------------------------------------------
    def push(self, request_id: str, chunk, offset: int | None = None
             ) -> PushOutcome:
        # Accept a real AudioChunk (the contract type) or a bare PCM array
        # (buffer-level tests that do not model a producer).
        pcm = chunk.pcm if hasattr(chunk, "pcm") else chunk
        seq = int(getattr(chunk, "seq", 0))
        data = np.asarray(pcm, dtype=np.float32).reshape(-1)
        frames = int(data.size)
        if offset is None:
            offset = self.stats["pushed_frames"] - self.stats["dropped_frames"]
        if frames <= 0:
            return PushOutcome(False, EMPTY)
        if frames > self._capacity:
            self.stats["rejected_pushes"] += 1
            return PushOutcome(False, TOO_LARGE)
        if self._policy == CAPTURED:
            dropped = 0
            while self._frames + frames > self._capacity and self._items:
                item = self._items.pop(0)
                left = len(item[0]) - item[1]
                self._frames -= left
                dropped += left
                self.stats["dropped_frames"] += left
                self.stats["dropped_items"] += 1
            if dropped:
                self.stats["overflow_events"] += 1
            if self._frames + frames > self._capacity:
                self.stats["rejected_pushes"] += 1
                return PushOutcome(False, BUSY)
            self._append(data, request_id, offset, seq)
            return PushOutcome(True,
                               OVERFLOW_DROPPED if dropped else OK, dropped)
        if self._frames + frames > self._capacity:
            if self._policy == CONTROL:
                self.stats["rejected_pushes"] += 1
                return PushOutcome(False, BUSY)
            # TTS: never silently drop ready synthesized audio.
            self.stats["backpressure_events"] += 1
            return PushOutcome(False, BACKPRESSURE)
        self._append(data, request_id, offset, seq)
        return PushOutcome(True, OK)

    def _append(self, data: np.ndarray, request_id: str, offset: int,
                seq: int) -> None:
        self._items.append([data, 0, str(request_id), int(offset), int(seq)])
        self._frames += int(data.size)
        self.stats["pushed_frames"] += int(data.size)
        self.stats["pushed_items"] += 1
        self.stats["peak_frames"] = max(self.stats["peak_frames"], self._frames)

    # -- consumer (audio callback) ---------------------------------------
    def take_into(self, out: np.ndarray
                  ) -> list[tuple[str, int, int]]:
        """Fill ``out``; never blocks, never copies more than requested.

        Returns ``[(request_id, frames, sample_offset), ...]`` in play order.
        """
        consumed: list[tuple[str, int, int]] = []
        need = int(out.size)
        pos = 0
        while pos < need and self._items:
            item = self._items[0]
            pcm, item_pos, request_id, start_offset, _seq = item
            take = min(need - pos, len(pcm) - item_pos)
            if take <= 0:
                self._items.pop(0)
                continue
            out[pos:pos + take] = pcm[item_pos:item_pos + take]
            offset = start_offset + item_pos
            pos += take
            item[1] += take
            self._frames -= take
            self.stats["taken_frames"] += take
            if (consumed and consumed[-1][0] == request_id
                    and consumed[-1][2] + consumed[-1][1] == offset):
                rid, frames, off = consumed[-1]
                consumed[-1] = (rid, frames + take, off)
            else:
                consumed.append((request_id, take, offset))
            if item[1] >= len(pcm):
                self._items.pop(0)
                self.stats["taken_items"] += 1
        return consumed

    # -- control ----------------------------------------------------------
    def clear(self) -> list[tuple[str, int, int]]:
        left: list[tuple[str, int, int]] = []
        for pcm, pos, request_id, start_offset, _seq in self._items:
            frames = len(pcm) - pos
            if left and left[-1][0] == request_id \
                    and left[-1][2] + left[-1][1] == start_offset + pos:
                rid, acc, off = left[-1]
                left[-1] = (rid, acc + frames, off)
            else:
                left.append((request_id, frames, start_offset + pos))
            self.stats["cleared_frames"] += frames
        self._items = []
        self._frames = 0
        return left

    def drop_request(self, request_id: str) -> int:
        dropped = 0
        kept: list[list] = []
        for item in self._items:
            if item[2] == str(request_id):
                dropped += len(item[0]) - item[1]
            else:
                kept.append(item)
        self._items = kept
        self._frames -= dropped
        self.stats["cleared_frames"] += dropped
        return dropped


class PlaybackSink:
    """Device callback stand-in with the underrun taxonomy and lifecycle.

    ``tick`` follows the pinned semantics of ``tests/test_underrun_semantics``:
    a short callback while the request is active and unfinished is an
    underrun; a short callback after the request finished is a tail; an empty
    callback after the request finished is idle. ``played_frames`` is the
    playback fact (the harness ``SinkLedger``): ACKs are derived from it and
    never the other way round.
    """

    TERMINAL = frozenset({"completed", "cancelled", "failed"})

    def __init__(self, callback_frames: int = 240,
                 sample_rate: int = 24_000) -> None:
        self.callback_frames = int(callback_frames)
        self.sample_rate = int(sample_rate)
        self.lifecycle = "idle"
        self.terminal_reason = ""
        self.stats = {
            "callbacks": 0, "played_frames": 0,
            "underruns": 0, "partial_underruns": 0, "starved_frames": 0,
            "tail_callbacks": 0, "tail_frames": 0, "idle_callbacks": 0,
        }

    @property
    def callback_period_ms(self) -> float:
        if self.sample_rate <= 0:
            return 0.0
        return self.callback_frames * 1000.0 / self.sample_rate

    @property
    def terminal(self) -> bool:
        return self.lifecycle in self.TERMINAL

    def start(self) -> bool:
        if self.lifecycle != "idle":
            return False
        self.lifecycle = "playing"
        return True

    def tick(self, buffer: ChunkBuffer, stream_done: bool
             ) -> tuple[list[tuple[str, int, int]], np.ndarray]:
        if self.lifecycle != "playing":
            raise RuntimeError(
                f"PlaybackSink.tick() in lifecycle {self.lifecycle!r}")
        out = np.zeros(self.callback_frames, dtype=np.float32)
        consumed = buffer.take_into(out)
        taken = sum(frames for _, frames, _ in consumed)
        self.stats["callbacks"] += 1
        self.stats["played_frames"] += taken
        missing = self.callback_frames - taken
        if missing > 0:
            if stream_done:
                if taken > 0:
                    self.stats["tail_callbacks"] += 1
                    self.stats["tail_frames"] += missing
                else:
                    self.stats["idle_callbacks"] += 1
            else:
                self.stats["underruns"] += 1
                if taken > 0:
                    self.stats["partial_underruns"] += 1
                self.stats["starved_frames"] += missing
        return consumed, out[:taken].copy()

    # -- lifecycle: exactly one terminal ---------------------------------
    def complete(self) -> None:
        self._set_terminal("completed")

    def cancel(self, reason: str = "cancelled") -> None:
        self._set_terminal("cancelled", reason)

    def fail(self, reason: str = "error") -> None:
        self._set_terminal("failed", reason)

    def _set_terminal(self, state: str, reason: str = "") -> None:
        if self.terminal:
            raise AssertionError(
                f"second terminal {state!r} after {self.lifecycle!r}")
        self.lifecycle = state
        self.terminal_reason = str(reason)

    def snapshot(self) -> dict:
        data = {"lifecycle": self.lifecycle,
                "terminal_reason": self.terminal_reason,
                "callback_frames": self.callback_frames,
                "sample_rate": self.sample_rate,
                "callback_period_ms": self.callback_period_ms}
        data.update(self.stats)
        return data


class AckTracker:
    """Derive ACKs from sink facts and validate them with B's ordering.

    One producer only (the playback consumer). ``consumed`` is cumulative
    frames taken by the callback (T6); there is deliberately no T7/audible
    ACK because an in-memory callback cannot hear anything.
    """

    def __init__(self, request_id: str, sink_id: str = "playback_out",
                 epoch: int = 1) -> None:
        self.request_id = str(request_id)
        self.sink_id = str(sink_id)
        self.epoch = int(epoch)
        self.seq = 0
        self.ordering = AckOrdering()
        self.ack_log: list[dict] = []
        self.consumed = 0
        self.buffered = 0
        self.registered = False

    def _next_seq(self) -> int:
        self.seq += 1
        return self.seq

    def _observe(self, kind: str, frames: int) -> dict:
        ack = {"request_id": self.request_id, "epoch": self.epoch,
               "sink_id": self.sink_id, "seq": self._next_seq(),
               "kind": kind, "frames": int(frames),
               "sample_rate": 24_000, "timestamp": float(self.seq)}
        ok, reason = self.ordering.observe(ack)
        ack["_accepted"] = ok
        ack["_reason"] = reason
        self.ack_log.append(ack)
        return ack

    def on_registered(self) -> dict:
        self.registered = True
        return self._observe("registered", 0)

    def on_buffered(self, gauge_frames: int) -> dict:
        self.buffered = int(gauge_frames)
        return self._observe("buffered", self.buffered)

    def on_consumed(self, cumulative_frames: int) -> dict:
        self.consumed = int(cumulative_frames)
        return self._observe("consumed", self.consumed)

    def seal(self) -> None:
        self.ordering.seal(self.request_id, self.epoch)

    def late_consumed(self, frames: int) -> dict:
        """An ACK that arrives after the terminal seal (must not resurrect)."""
        return self._observe("consumed", int(frames))

    def snapshot(self) -> dict:
        return {"request_id": self.request_id, "epoch": self.epoch,
                "registered": self.registered, "consumed": self.consumed,
                "buffered": self.buffered, "acks": len(self.ack_log),
                "ordering": self.ordering.snapshot()}


@dataclass
class DriveResult:
    assembled: np.ndarray
    consumed: list[tuple[str, int, int]]
    blocked_ticks: int
    started_at_frames: int
    terminal: str | None
    terminal_event: object
    lifecycle: str
    lifecycle_reason: str
    buffer: dict
    sink: dict
    events: tuple = ()
    steps: int = 0
    residual: list[tuple[str, int, int]] = field(default_factory=list)
    delivered_frames: int = 0
    script_frames: int = 0
    error: BaseException | None = None
    anomalies: list = field(default_factory=list)
    acks: list = field(default_factory=list)
    ack_snapshot: dict = field(default_factory=dict)
    t6_frames: int = 0
    t7_frames: int = 0  # always 0: no audible mark exists in L2

    def accounted_frames(self) -> int:
        return (self.delivered_frames
                + sum(frames for _, frames, _ in self.residual)
                + (self.terminal_event.discarded_frames
                   if self.terminal_event is not None else 0))

    def delivers_expected_content(self) -> bool:
        """Every delivered segment equals the expected PCM at its offset."""
        from fakes.fake_tts_backend import expected_pcm
        full = expected_pcm(max(self.script_frames, 1))
        pos = 0
        for _, frames, offset in self.consumed:
            segment = self.assembled[pos:pos + frames]
            if not np.array_equal(segment, full[offset:offset + frames]):
                return False
            pos += frames
        return pos == len(self.assembled)


def drive(backend,
          *,
          buffer_frames: int = 4800,
          policy: str = TTS,
          callback_frames: int = 240,
          pre_roll_frames: int = 0,
          cancel_after: int | None = None,
          flush_after: int | None = None,
          token=None,
          consumer_error_after: int | None = None,
          max_steps: int = 100_000,
          max_ticks_per_gap: int = 5000) -> DriveResult:
    """Run one Fake request through buffer + sink + ACK deterministically.

    ``cancel_after`` / ``flush_after`` request the control action once that
    many chunks have been pulled. ``cancel_after`` drives B's ``CancelToken``
    (the caller may pass its own ``token``); ``flush_after`` uses the Fake's
    fault driver plus a sink-side buffer clear. ``consumer_error_after``
    raises :class:`ConsumerError` from the callback after N ticks.
    """
    if cancel_after is not None and flush_after is not None:
        raise ValueError("cancel_after and flush_after are exclusive")
    if cancel_after is not None and token is None:
        from auraloom_stream.core.cancellation import CancelToken
        token = CancelToken()
    buffer = ChunkBuffer("playback_out", buffer_frames, policy)
    sink = PlaybackSink(callback_frames, backend.scenario.sample_rate)
    ack = AckTracker(backend.request_id or "req-1")
    validator = ChunkValidator()
    gen = backend.stream(token=token)
    clock = backend.clock
    stream_done = False
    started = False
    last_tick = clock.now_ms()
    parts: list[np.ndarray] = []
    consumed_log: list[tuple[str, int, int]] = []
    blocked = 0
    pulled = 0
    pulled_frames = 0
    started_at_frames = 0
    control_sent = False
    error: BaseException | None = None
    residual: list[tuple[str, int, int]] = []
    steps = 0
    epoch = 1
    held = None

    def run_ticks(force: bool = False) -> None:
        nonlocal last_tick
        if consumer_error_after is not None \
                and sink.stats["callbacks"] >= int(consumer_error_after):
            raise ConsumerError(
                f"injected consumer error after {consumer_error_after} ticks")
        elapsed = clock.now_ms() - last_tick
        period = sink.callback_period_ms
        ticks = int(elapsed // period) if period > 0 else 0
        ticks = min(ticks, max_ticks_per_gap)
        if force and ticks == 0:
            ticks = 1
        if ticks:
            last_tick += ticks * period
        for _ in range(ticks):
            if consumer_error_after is not None \
                    and sink.stats["callbacks"] >= int(consumer_error_after):
                raise ConsumerError(
                    f"injected consumer error after {consumer_error_after} "
                    "ticks")
            consumed, pcm = sink.tick(buffer, stream_done)
            consumed_log.extend(consumed)
            parts.append(pcm)
            taken = sum(frames for _, frames, _ in consumed)
            if taken:
                ack.on_consumed(ack.consumed + taken)

    try:
        while steps < max_steps:
            steps += 1
            control = ("cancel" if cancel_after is not None
                       else "flush" if flush_after is not None else None)
            threshold = (cancel_after if cancel_after is not None
                         else flush_after)
            if (control is not None and not control_sent
                    and pulled >= int(threshold)):
                if control == "cancel":
                    token.cancel(CancelReason.STOPPED)
                else:
                    backend.flush()
                control_sent = True
                residual = buffer.clear()
                epoch += 1
                while True:
                    try:
                        next(gen)
                    except StopIteration:
                        stream_done = True
                        break
                    except GenerationError as exc:  # a fault beat the control
                        stream_done = True
                        error = exc
                        break
                    else:
                        raise AssertionError(
                            "Fake yielded a chunk after cancel/flush")
                break
            # producer
            if not stream_done and not buffer.full:
                if held is None:
                    try:
                        held = next(gen)
                    except StopIteration:
                        stream_done = True
                    except GenerationError as exc:
                        stream_done = True
                        error = exc
                    else:
                        validator.check(held, pulled)
                if held is not None:
                    outcome = buffer.push(backend.request_id, held,
                                          offset=pulled_frames)
                    if outcome.accepted:
                        if started:
                            ack.on_buffered(buffer.frames)
                        pulled += 1
                        pulled_frames += int(held.frames)
                        held = None
                    elif outcome.reason == BACKPRESSURE:
                        # TTS policy: the producer waits outside the callback
                        # and retries after the consumer frees space.
                        blocked += 1
                    else:
                        raise AssertionError(
                            f"buffer rejected chunk: {outcome}")
            elif not stream_done:
                blocked += 1
            # pre-roll / playback start
            if not started and ((buffer.frames > 0
                                 and buffer.frames >= pre_roll_frames)
                                or stream_done):
                started_at_frames = buffer.frames
                sink.start()
                ack.on_registered()
                ack.on_buffered(buffer.frames)
                started = True
                last_tick = clock.now_ms()
            # consumer callbacks that fit in the elapsed virtual time
            if started:
                run_ticks(force=(held is not None)
                          or (stream_done and not buffer.empty)
                          or (buffer.full and not stream_done))
            if stream_done and (not started or buffer.empty):
                break
        else:
            raise AssertionError("drive() did not converge")
    except ConsumerError as exc:
        error = exc
        stream_done = True
    finally:
        terminal_event = backend.terminal_event()
        if error is not None:
            if not control_sent:
                residual = buffer.clear()
            if not sink.terminal:
                sink.fail(reason=type(error).__name__)
            terminal = EV_ERROR if backend.terminal_kind() is None else \
                backend.terminal_kind()
        elif control_sent:
            terminal = backend.terminal_kind()
            if not sink.terminal:
                sink.cancel(reason=str(terminal))
        elif backend.terminal_kind() == EV_DONE or (
                stream_done and backend.terminal_kind() is None):
            while not buffer.empty:
                consumed, pcm = sink.tick(buffer, stream_done=True)
                consumed_log.extend(consumed)
                parts.append(pcm)
                taken = sum(frames for _, frames, _ in consumed)
                if taken:
                    ack.on_consumed(ack.consumed + taken)
            if not sink.terminal:
                sink.complete()
            terminal = EV_DONE
        else:
            terminal = backend.terminal_kind()
            if not sink.terminal:
                sink.cancel(reason=str(terminal))
        ack.seal()
        assembled = (np.concatenate(parts) if parts
                     else np.zeros(0, dtype=np.float32))
        gen.close()

    return DriveResult(
        assembled=assembled.astype(np.float32),
        consumed=consumed_log,
        blocked_ticks=blocked,
        started_at_frames=started_at_frames,
        terminal=terminal,
        terminal_event=terminal_event,
        lifecycle=sink.lifecycle,
        lifecycle_reason=sink.terminal_reason,
        buffer=buffer.snapshot(),
        sink=sink.snapshot(),
        events=backend.events,
        steps=steps,
        residual=residual,
        delivered_frames=int(assembled.size),
        script_frames=backend.scenario.audio_frames(),
        error=error,
        anomalies=list(validator.anomalies),
        acks=list(ack.ack_log),
        ack_snapshot=ack.snapshot(),
        t6_frames=int(ack.consumed),
        t7_frames=0,
    )
