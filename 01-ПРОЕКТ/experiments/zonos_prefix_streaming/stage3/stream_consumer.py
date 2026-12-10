"""Cancellation primitives and the experimental playback consumer.

Research only - nothing here is imported by the product. The consumer is a
separate sink with independent telemetry (``no parallel production
playback``): it never touches ``MicBridge``, ``LiveEngine`` or the production
playback queues.

Timeline ownership:
  T5  first PCM handed to the consumer      (push)
  T5b buffer start threshold reached       (threshold)
  T6  device/consumer callback took samples (first take)
T7 is never produced here: it needs a real acoustic measurement.
"""

from __future__ import annotations

import threading
import time
from collections import deque

import numpy as np

_PERF = time.perf_counter


class Cancelled(Exception):
    """Raised at a cancellation point. Carries the reason and the timestamps."""

    def __init__(self, reason: str, ack_ts: float | None = None):
        super().__init__(reason or "cancelled")
        self.reason = reason
        self.ack_ts = ack_ts


class CancelToken:
    """Thread-safe cancellation with a reason and a monotonic timestamp."""

    def __init__(self) -> None:
        self._event = threading.Event()
        self._lock = threading.Lock()
        self.reason = ""
        self.ts: float | None = None

    def cancel(self, reason: str = "") -> bool:
        with self._lock:
            if self._event.is_set():
                return False
            self.reason = reason
            self.ts = _PERF()
            self._event.set()
            return True

    def is_set(self) -> bool:
        return self._event.is_set()

    def check(self) -> None:
        if self._event.is_set():
            raise Cancelled(self.reason, self.ts)

    def wait(self, timeout: float | None = None) -> bool:
        return self._event.wait(timeout)


class BufferOverflow(Exception):
    """Bounded buffer full for longer than the explicit timeout."""


class StreamingConsumer:
    """Experimental playback consumer for the prefix stream.

    ``device`` is a PortAudio output index; when None the consumer runs a
    real-time device-clock simulation (no sound card needed). The queue is
    bounded by seconds of audio; the producer waits outside the callback and
    fails explicitly on a real overflow. Adaptive pre-roll mirrors Stage 1
    (1.5 x P90 observed inter-fragment gap, clamped to 100..1000 ms); a fixed
    pre-roll can be selected instead.

    Telemetry is per consumer instance and never shared with production.
    """

    def __init__(self, sample_rate: int = 44_100, device: int | None = None,
                 blocksize: int = 1024, max_buffer_s: float = 30.0,
                 adaptive: bool = True, fixed_preroll_ms: float | None = None,
                 clock_speed: float = 1.0, push_delay_ms: float = 0.0,
                 overflow_timeout_s: float = 10.0, persistent: bool = False):
        self.sr = int(sample_rate)
        self.device = device
        self.blocksize = int(blocksize)
        self.max_buffer_s = float(max_buffer_s)
        self.adaptive = bool(adaptive)
        self.fixed_preroll_s = (None if fixed_preroll_ms is None
                               else float(fixed_preroll_ms) / 1000.0)
        self.clock_speed = float(clock_speed)
        self.push_delay_ms = float(push_delay_ms)
        self.overflow_timeout_s = float(overflow_timeout_s)
        # Persistent sinks keep the device stream open across runs (the
        # environment has a known PortAudio open/close hazard); reset()
        # restores per-run telemetry without reopening the device.
        self.persistent = bool(persistent)

        self._cond = threading.Condition()
        self._q: deque = deque()
        self._q_samples = 0
        self._arrivals: list[float] = []
        self._durations: list[float] = []
        self._gaps: list[float] = []

        self.started = False          # playback started (T5b reached)
        self.finished = False         # no more fragments will be pushed
        self.cancelled = False
        self.playback_stopped = False

        self.t5b: float | None = None
        self.t6: float | None = None
        self.last_take_ts: float | None = None
        self.drained_ts: float | None = None

        self.pushes = 0
        self.push_samples = 0
        self.taken_samples = 0
        self.underruns = 0
        self.underrun_frames = 0
        self.dropped_samples = 0
        self.discarded_on_cancel = 0
        self.overflow_events = 0
        self.max_q_samples = 0
        self.device_measured = False
        self.error = ""

        self._stream = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._stalled = False

    def stall(self, on: bool = True) -> None:
        """Fault injection: a hung device consumes nothing (soak phase only)."""
        with self._cond:
            self._stalled = bool(on)

    # ------------------------------------------------------------------ reuse
    def reset(self) -> None:
        """Clear per-run telemetry for the next run on a persistent sink."""
        with self._cond:
            if self._q_samples:
                raise RuntimeError("reset while the consumer still holds audio")
            self._arrivals.clear()
            self._durations.clear()
            self._gaps.clear()
            self.started = False
            self.finished = False
            self.cancelled = False
            self.playback_stopped = False
            self.t5b = self.t6 = self.last_take_ts = self.drained_ts = None
            self.pushes = self.push_samples = self.taken_samples = 0
            self.underruns = self.underrun_frames = self.dropped_samples = 0
            self.discarded_on_cancel = self.overflow_events = self.max_q_samples = 0

    @property
    def pending_samples(self) -> int:
        with self._cond:
            return self._q_samples

    def close(self) -> None:
        """Stop the device stream / clock thread (persistent sink teardown)."""
        self._stop.set()
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception as exc:  # noqa: BLE001
                self.error = f"{type(exc).__name__}: {exc}"
            self._stream = None
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None

    # ------------------------------------------------------------------ start
    def start(self) -> "StreamingConsumer":
        if self.device is not None:
            import sounddevice as sd
            self._stream = sd.OutputStream(device=self.device, channels=1,
                                           samplerate=self.sr, dtype="float32",
                                           blocksize=self.blocksize,
                                           callback=self._callback)
            self._stream.start()
            self.device_measured = True
        else:
            self._thread = threading.Thread(target=self._clock_thread, daemon=True)
            self._thread.start()
        return self

    # ------------------------------------------------------------------ push
    def push(self, pcm: np.ndarray, cancel: CancelToken | None = None) -> float:
        """Enqueue a fragment; returns the T5 timestamp of this hand-off.

        Blocks (outside any audio callback) while the bounded buffer is full.
        A cancel token releases the wait immediately; a real overflow after
        ``overflow_timeout_s`` raises ``BufferOverflow`` - never a silent drop.
        """
        ts = _PERF()
        pcm = np.asarray(pcm, dtype=np.float32).reshape(-1)
        if not pcm.size:
            return ts
        if self.push_delay_ms > 0:  # slow hand-off scenario, cancellable
            end = _PERF() + self.push_delay_ms / 1000.0
            while _PERF() < end:
                if cancel is not None and cancel.is_set():
                    raise Cancelled(cancel.reason, cancel.ts)
                time.sleep(min(0.005, max(0.0, end - _PERF())))
        deadline = _PERF() + self.overflow_timeout_s
        with self._cond:
            while self._q_samples / self.sr >= self.max_buffer_s and not self.cancelled:
                if cancel is not None and cancel.is_set():
                    raise Cancelled(cancel.reason, cancel.ts)
                if _PERF() > deadline:
                    self.overflow_events += 1
                    raise BufferOverflow(
                        f"consumer buffer full: {self._q_samples} samples "
                        f"({self._q_samples / self.sr:.2f} s)")
                self._cond.wait(0.02)
            if self.cancelled:
                raise Cancelled("consumer cancelled")
            self._q.append(pcm)
            self._q_samples += len(pcm)
            self.max_q_samples = max(self.max_q_samples, self._q_samples)
            self.pushes += 1
            self.push_samples += len(pcm)
            self._arrivals.append(ts)
            self._durations.append(len(pcm) / self.sr)
            if len(self._arrivals) > 1:
                self._gaps.append(self._arrivals[-1] - self._arrivals[-2])
            if not self.started:
                need = self.start_threshold_s()
                buffered = self._q_samples / self.sr
                if buffered >= need and self.pushes >= 1:
                    self.started = True
                    self.t5b = _PERF()
            self._cond.notify_all()
        return ts

    def start_threshold_s(self) -> float:
        if self.fixed_preroll_s is not None:
            return self.fixed_preroll_s
        if not self._gaps:
            return 0.1
        p90 = float(np.percentile(self._gaps, 90))
        return min(1.0, max(0.1, 1.5 * p90))

    # ------------------------------------------------------------------ take
    def _take(self, frames: int) -> np.ndarray:
        out = np.zeros(frames, np.float32)
        took = 0
        with self._cond:
            if not self.started or self.playback_stopped or self._stalled:
                return out
            while took < frames and self._q:
                head = self._q[0]
                take = min(frames - took, len(head))
                out[took:took + take] = head[:take]
                if take == len(head):
                    self._q.popleft()
                else:
                    self._q[0] = head[take:]
                self._q_samples -= take
                took += take
            if took:
                now = _PERF()
                if self.t6 is None:
                    self.t6 = now
                self.last_take_ts = now
                self.taken_samples += took
                self._cond.notify_all()
            starved = took < frames and not (self.finished and not self._q)
            if starved:
                self.underruns += 1
                self.underrun_frames += frames - took
        return out

    def _callback(self, outdata, frames, time_info, status):
        try:
            if status and getattr(status, "output_underflow", False):
                self.underruns += 1
        except Exception:  # noqa: BLE001
            pass
        outdata[:, 0] = self._take(frames)

    def _clock_thread(self) -> None:
        period = self.blocksize / float(self.sr) / self.clock_speed
        while not self._stop.is_set():
            self._take(self.blocksize)
            time.sleep(period)

    # ------------------------------------------------------------------ end
    def finish(self, timeout: float = 60.0) -> float | None:
        """No more fragments: wait until the device/clock consumed all of them."""
        with self._cond:
            self.finished = True
            self._cond.notify_all()
        end = _PERF() + timeout
        while _PERF() < end:
            with self._cond:
                if self._q_samples == 0:
                    break
            time.sleep(0.01)
        # one block tail is still in the device buffer; T9 = last take.
        self.drained_ts = self.last_take_ts
        if self.persistent:
            return self.drained_ts
        self.close()
        return self.drained_ts

    def cancel(self, fade_ms: int = 25) -> dict:
        """Stop playback now: clear the queue, account the residual PCM."""
        residual = 0
        with self._cond:
            self.cancelled = True
            residual = self._q_samples
            self.discarded_on_cancel += residual
            self._q.clear()
            self._q_samples = 0
            if self.started:
                self.playback_stopped = True
            self._cond.notify_all()
        return {"residual_pcm_samples": residual,
                "residual_pcm_ms": round(residual * 1000.0 / self.sr, 1),
                "playback_stopped": self.playback_stopped,
                "fade_ms": fade_ms,
                "note": "samples already in the device buffer cannot be recalled"}

    def summary(self) -> dict:
        return {
            "device_measured": self.device_measured,
            "pushes": self.pushes,            "push_samples": self.push_samples,
            "taken_samples": self.taken_samples,
            "underruns": self.underruns,
            "underrun_frames": self.underrun_frames,
            "dropped_samples": self.dropped_samples,
            "discarded_on_cancel": self.discarded_on_cancel,
            "overflow_events": self.overflow_events,
            "max_q_samples": self.max_q_samples,
            "max_q_ms": round(self.max_q_samples * 1000.0 / self.sr, 1),
            "t5b": self.t5b,
            "t6": self.t6,
            "last_take_ts": self.last_take_ts,
            "start_threshold_ms": round(self.start_threshold_s() * 1000.0, 1),
            "error": self.error,
        }
