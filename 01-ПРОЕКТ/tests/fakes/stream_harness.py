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
* ``drive()`` - deterministic interleaving of producer pulls and consumer
  callbacks on the Fake's virtual clock. No threads, no sleeps, no device.

Every chunk keeps its ``sample_offset`` so a test can prove that delivered
audio is exactly the expected slice - even when a capture-policy buffer drops
the oldest frames.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from fakes.fake_tts_backend import (
    EV_DONE,
    EV_ERROR,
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


@dataclass(frozen=True)
class PushOutcome:
    accepted: bool
    reason: str
    dropped_frames: int = 0


class ChunkBuffer:
    """Bounded FIFO of PCM chunks with per-policy overflow behaviour."""

    def __init__(self, name: str = "playback_out", capacity_frames: int = 4800,
                 policy: str = TTS) -> None:
        if policy not in (TTS, CAPTURED, CONTROL):
            raise ValueError(f"unknown policy: {policy!r}")
        self.name = str(name)
        self._capacity = max(1, int(capacity_frames))
        self._policy = policy
        # item = [pcm, pos, request_id, start_offset]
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
    def push(self, request_id: str, pcm, offset: int = 0) -> PushOutcome:
        data = np.asarray(pcm, dtype=np.float32).reshape(-1)
        frames = int(data.size)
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
            self._append(data, request_id, offset)
            return PushOutcome(True,
                               OVERFLOW_DROPPED if dropped else OK, dropped)
        if self._frames + frames > self._capacity:
            if self._policy == CONTROL:
                self.stats["rejected_pushes"] += 1
                return PushOutcome(False, BUSY)
            # TTS: never silently drop ready synthesized audio.
            self.stats["backpressure_events"] += 1
            return PushOutcome(False, BACKPRESSURE)
        self._append(data, request_id, offset)
        return PushOutcome(True, OK)

    def _append(self, data: np.ndarray, request_id: str, offset: int) -> None:
        self._items.append([data, 0, str(request_id), int(offset)])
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
            pcm, item_pos, request_id, start_offset = item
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
        for pcm, pos, request_id, start_offset in self._items:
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
    callback after the request finished is idle.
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
          max_steps: int = 100_000,
          max_ticks_per_gap: int = 5000) -> DriveResult:
    """Run one Fake request through buffer + sink deterministically.

    ``cancel_after`` / ``flush_after`` request the control action once that
    many chunks have been pulled; queued audio is then discarded (played audio
    is never rolled back) and the generator is drained to its terminal event.
    """
    if cancel_after is not None and flush_after is not None:
        raise ValueError("cancel_after and flush_after are exclusive")
    buffer = ChunkBuffer("playback_out", buffer_frames, policy)
    sink = PlaybackSink(callback_frames, backend.scenario.sample_rate)
    gen = backend.stream()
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

    def run_ticks(force: bool = False) -> None:
        nonlocal last_tick
        elapsed = clock.now_ms() - last_tick
        period = sink.callback_period_ms
        ticks = int(elapsed // period) if period > 0 else 0
        ticks = min(ticks, max_ticks_per_gap)
        if force and ticks == 0:
            ticks = 1
        if ticks:
            last_tick += ticks * period
        for _ in range(ticks):
            consumed, pcm = sink.tick(buffer, stream_done)
            consumed_log.extend(consumed)
            parts.append(pcm)

    while steps < max_steps:
        steps += 1
        control = ("cancel" if cancel_after is not None
                   else "flush" if flush_after is not None else None)
        threshold = cancel_after if cancel_after is not None else flush_after
        if (control is not None and not control_sent
                and pulled >= int(threshold)):
            if control == "cancel":
                backend.cancel()
            else:
                backend.flush()
            control_sent = True
            residual = buffer.clear()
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
            try:
                chunk = next(gen)
            except StopIteration:
                stream_done = True
            except GenerationError as exc:
                stream_done = True
                error = exc
            else:
                outcome = buffer.push(backend.request_id, chunk,
                                      offset=pulled_frames)
                if not outcome.accepted:
                    raise AssertionError(f"buffer rejected chunk: {outcome}")
                pulled += 1
                pulled_frames += int(chunk.size)
        elif not stream_done:
            blocked += 1
        # pre-roll / playback start
        if not started and ((buffer.frames > 0
                             and buffer.frames >= pre_roll_frames)
                            or stream_done):
            started_at_frames = buffer.frames
            sink.start()
            started = True
            last_tick = clock.now_ms()
        # consumer callbacks that fit in the elapsed virtual time
        if started:
            run_ticks(force=(stream_done and not buffer.empty)
                            or (buffer.full and not stream_done))
        if stream_done and (not started or buffer.empty):
            break
    else:
        raise AssertionError("drive() did not converge")

    terminal_event = backend.terminal_event()
    terminal = terminal_event.kind if terminal_event is not None else None
    if error is not None:
        if not control_sent:
            residual = buffer.clear()
        sink.fail(reason=type(error).__name__)
        terminal = EV_ERROR
    elif control_sent:
        sink.cancel(reason=str(terminal))
    elif terminal == EV_DONE or (stream_done and terminal is None):
        while not buffer.empty:
            consumed, pcm = sink.tick(buffer, stream_done=True)
            consumed_log.extend(consumed)
            parts.append(pcm)
        sink.complete()
        terminal = EV_DONE
    else:
        sink.cancel(reason=str(terminal))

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
    )
