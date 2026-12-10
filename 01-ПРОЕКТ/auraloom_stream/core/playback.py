"""M-06 ``core.playback`` - AudioPlayback contract, one owner per sink.

Contract: ``Documentation/REPORTS/STREAMING_ENGINE_CONTRACTS.md`` §M-06.

Absorbs the four device hosts into one contract:

* ``MicBridge._out`` + ``_mix_out`` (cable: mic mix, duck ramp, limiter)
* ``MicBridge._mon`` + ``_mix_mon`` (monitor: outgoing duplicate + incoming)
* ``LiveEngine._play_stream``/``_ensure_playback``/``_drain_play`` (fallback)
* ``LiveEngine._incoming_stream``/``_ensure_incoming_playback`` (fallback)

The mixing/routing policy of ``MicBridge`` (mic -> CABLE, ducking, limiter)
stays where it is; ``AudioPlayback`` owns the TTS part and the device
lifecycle only.

Hard rules (each one is an existing, proven defect fix):

* Exactly one playback owner per sink at a time (SR-10). Ownership is
  claimed in :class:`SinkOwnerRegistry`; a second claimant is refused.
* Publication before start: the stream reference, actual sample rate and
  rescaled queue are published under the sink lock *before* ``start()``;
  the first callback must never see the queue in another rate domain
  (D-20 incoming, D-29 fallback).
* ``stop()``/``close()`` are never called while holding the sink lock that
  the callback takes (proven deadlock R-04/D-28).
* The device owns the clock (SR-09): playback is driven by the PortAudio
  callback; one resample at ingress, slow drift correction only.
* The callback only reads from the buffer, applies gain/duck/crossfade and
  writes ``outdata``; no I/O, no locks held across device calls, no
  allocation-heavy work.
* Device negotiation: try the remembered rate first, then the device
  default, then the source rate and common rates; on start failure roll the
  published reference back under the lock and close outside it (D-17).
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from .errors import PlaybackOwnerConflict
from .types import Sink

#: Same order as ``LiveEngine.PLAYBACK_RATES``; the device decides, and 24 kHz
#: is not assumed (WASAPI cable often refuses it - D-17).
PLAYBACK_RATE_CANDIDATES: tuple[int, ...] = (24000, 48000, 44100, 32000, 16000)


class PlaybackState(StrEnum):
    CLOSED = "closed"
    OPENING = "opening"
    RUNNING = "running"
    REOPENING = "reopening"
    STOPPING = "stopping"
    STOPPED = "stopped"
    FAILED = "failed"


@dataclass(frozen=True)
class PlaybackConfig:
    """Device and mixing parameters of one sink owner."""

    sink: Sink
    device: int | None = None
    gain: float = 1.0
    duck_gain: float = 0.0
    crossfade_ms: int = 10
    cancel_fade_ms: int = 25
    underrun_fade_ms: int = 5
    block_frames: int = 1024
    preferred_rate: int = 0

    def __post_init__(self) -> None:
        if self.block_frames <= 0:
            raise ValueError("block_frames must be > 0")
        if not (0.0 <= self.gain <= 4.0):
            raise ValueError("gain out of range")


def rate_candidates(preferred: int = 0, device_default: int = 0,
                    source_rate: int = 24000,
                    extra: tuple[int, ...] = PLAYBACK_RATE_CANDIDATES
                    ) -> tuple[int, ...]:
    """Ordered unique candidate rates: preferred, source, device, common.

    Absorbs ``LiveEngine._incoming_rate_candidates``: the remembered rate of
    the last successful open first (reopen is cheapest), then the source
    rate, then the device default, then the common list. The device still
    decides - a candidate is only a proposal to ``sd.check_output_settings``.
    """
    rates: list[int] = []
    for value in (preferred, source_rate, device_default, *extra):
        try:
            rate = int(round(float(value)))
        except (TypeError, ValueError):
            continue
        if rate > 0 and rate not in rates:
            rates.append(rate)
    return tuple(rates)


class AudioPlayback(Protocol):
    """One playback owner for one sink (implemented in a later phase)."""

    sink: Sink

    @property
    def state(self) -> PlaybackState:
        ...

    @property
    def running(self) -> bool:
        ...

    @property
    def sample_rate(self) -> int:
        """The rate the device actually accepted (0 before the first open)."""
        ...

    def start(self) -> None:
        """Open and start the device stream (publication before start)."""
        ...

    def stop(self, timeout: float = 5.0) -> None:
        """Stop and close; never called under the callback's lock."""
        ...

    def reopen(self, device: int | None = None) -> str:
        """Reopen after device loss. Returns "" on success, else a reason."""
        ...

    def set_gain(self, gain: float) -> None:
        ...

    def set_duck(self, ducked: bool) -> None:
        ...

    def pending_ms(self) -> float:
        ...

    def snapshot(self) -> dict:
        ...


class SinkOwnerRegistry:
    """Exactly one playback owner per sink, per migration phase.

    The handoff rule is ``release(old)`` then ``claim(new)`` - never both at
    once. This class is the machine-checkable form of the "one owner"
    invariant that two Stage 3 reviews named as the main risk (R-07).
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._owners: dict[Sink, str] = {}

    def claim(self, sink: Sink, owner_id: str) -> None:
        owner_id = str(owner_id or "")
        if not owner_id:
            raise ValueError("owner_id is required")
        with self._lock:
            current = self._owners.get(sink)
            if current is not None and current != owner_id:
                raise PlaybackOwnerConflict(
                    f"{sink.value} already owned by {current}")
            self._owners[sink] = owner_id

    def release(self, sink: Sink, owner_id: str) -> bool:
        with self._lock:
            if self._owners.get(sink) != str(owner_id):
                return False
            del self._owners[sink]
            return True

    def owner(self, sink: Sink) -> str | None:
        with self._lock:
            return self._owners.get(sink)

    def snapshot(self) -> dict:
        with self._lock:
            return {s.value: o for s, o in self._owners.items()}


__all__ = [
    "PLAYBACK_RATE_CANDIDATES", "PlaybackState", "PlaybackConfig",
    "rate_candidates", "AudioPlayback", "SinkOwnerRegistry",
]
