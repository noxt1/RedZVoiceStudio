"""Swappable stage adapters of the streaming prototype.

The engine core talks only to these protocols - it never imports a model,
a backend id or a language-pair class. ASR, MT and TTS can therefore be
replaced (fake, opus-mt, Zonos, a future own model) without touching the
session/scheduler/routing code, which is the ROADMAP Stage 3 requirement.

Adapters run in the engine host; the GUI host never imports an
implementation. All PCM is mono float32 in [-1, 1].
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterator, Protocol, runtime_checkable

import numpy as np

from .cancellation import CancelToken
from .types import AudioChunk, SynthParams


@dataclass(frozen=True)
class AsrResult:
    """One ASR result; ``text`` empty means nothing was recognised."""

    text: str = ""
    lang: str = ""
    lang_probability: float = 0.0
    duration_ms: int = 0
    reason: str = ""

    @property
    def ok(self) -> bool:
        return bool(self.text.strip())


@runtime_checkable
class AsrAdapter(Protocol):
    """Speech recognition for one segment."""

    def transcribe(self, pcm: np.ndarray, sample_rate: int,
                   language: str | None, partial: bool,
                   token: CancelToken) -> AsrResult:
        ...


@runtime_checkable
class MtAdapter(Protocol):
    """Machine translation with a per-direction context window."""

    def translate(self, text: str, src: str, dst: str,
                  context: tuple[str, ...], token: CancelToken) -> str:
        ...


@runtime_checkable
class TtsAdapter(Protocol):
    """Streaming synthesis; yields AudioChunk objects and honours token."""

    def stream(self, text: str, lang: str, params: SynthParams,
               token: CancelToken) -> Iterator[AudioChunk]:
        ...


@runtime_checkable
class EchoDetector(Protocol):
    """Guards the loopback from the owner's own just-spoken voice."""

    def is_own_voice(self, text: str) -> bool:
        ...


@dataclass(frozen=True)
class AdapterSet:
    """The three model-facing stages plus the optional echo guard.

    Immutable on purpose: the engine swaps the whole set under its lock, so
    a segment never sees ASR from one generation and TTS from another.
    """

    asr: AsrAdapter
    mt: MtAdapter
    tts: TtsAdapter
    echo: EchoDetector | None = None


__all__ = ["AsrResult", "AsrAdapter", "MtAdapter", "TtsAdapter",
           "EchoDetector", "AdapterSet"]
