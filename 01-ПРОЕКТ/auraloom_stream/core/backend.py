"""M-02 ``core.backend`` - I-01: TTSBackend protocol + capabilities.

Contract: ``Documentation/REPORTS/STREAMING_ENGINE_CONTRACTS.md`` §I-01.

This is the *only* model-specific interface. Everything else in the engine
(scheduler, buffer, playback, metrics) consumes ``BackendCapabilities``,
``AudioChunk`` and opaque conditioning artifacts - it never asks for a
model name (SR-01).

Absorption: the existing ``tools/tts_backends.TtsBackend`` is the starting
point. The new protocol keeps ``load``, ``stream``, ``synth``, ``supports``,
``stats``, ``unload`` and ``warmup`` semantics and adds
``capabilities``, ``prepare_conditioning``, ``set_conditioning`` and the
cancel token. The old class becomes an *implementation* of this protocol;
it is never a second contract (AGENT_PARALLEL_WORK_PLAN.md §5).

Hard rules:

* ``stream()`` checks ``token`` at least once per yielded chunk and raises
  ``RequestCancelled`` promptly (SR-07).
* ``stream()`` never yields a chunk after ``token`` is set.
* ``prepare_conditioning()`` never writes the reference file and returns an
  immutable artifact (VC-01, CR-02).
* ``unload()`` releases the model and empties the CUDA cache; it is the
  only operation allowed to do so outside a switch transaction.
* Only one backend instance exists in the engine at a time; the protocol
  does not make a backend thread-safe (``thread_safe=False`` is honest).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable, Iterator, Protocol, runtime_checkable

import numpy as np

from .conditioning import ConditioningArtifact
from .types import AudioChunk, ReferenceInput, StreamingMode, SynthParams

#: Sentence enders and clause separators used by the planner. Same intent
#: as the existing ``_split_tts_chunks`` - policy, not a model constant.
_CLAUSE_SPLIT = re.compile(r"(?<=[.!?…;:])\s+|(?<=,)\s+")


@dataclass(frozen=True)
class BackendCapabilities:
    """What a backend can do - the scheduler never asks anything else.

    ``thread_safe`` is False for every backend today: the GPU invariant is
    one synthesis at a time, enforced by the model gate. ``deterministic``
    is False unless the backend proves identical output for identical
    params/seed (needed by the phrase cache and by parity checks).
    """

    streaming: StreamingMode
    native_sample_rate: int
    languages: tuple[str, ...]
    max_text_chars: int = 0
    chunk_ms_range: tuple[int, int] = (0, 0)
    hot_voice_swap: bool = False
    deterministic: bool = False
    thread_safe: bool = False

    def __post_init__(self) -> None:
        if int(self.native_sample_rate) <= 0:
            raise ValueError("native_sample_rate must be > 0")
        if self.max_text_chars < 0:
            raise ValueError("max_text_chars must be >= 0")
        lo, hi = (int(self.chunk_ms_range[0]), int(self.chunk_ms_range[1]))
        if lo < 0 or hi < lo:
            raise ValueError("chunk_ms_range must be (0 <= lo <= hi)")

    def supports(self, lang: str) -> bool:
        return (lang or "").lower().strip() in self.languages

    @property
    def is_incremental(self) -> bool:
        return self.streaming is StreamingMode.INCREMENTAL

    def as_record(self) -> dict:
        """Diagnostics-safe record (no model name, no paths)."""
        return {
            "streaming": self.streaming.value,
            "native_sample_rate": int(self.native_sample_rate),
            "languages": len(self.languages),
            "max_text_chars": int(self.max_text_chars),
            "chunk_ms_range": list(self.chunk_ms_range),
            "hot_voice_swap": bool(self.hot_voice_swap),
            "deterministic": bool(self.deterministic),
            "thread_safe": bool(self.thread_safe),
        }


def plan_text(capabilities: BackendCapabilities, text: str,
              max_clause_words: int = 8) -> tuple[str, ...]:
    """Split text according to capability, never according to model name.

    * ``INCREMENTAL`` - one request; the backend streams inside it.
    * ``CLAUSE`` / ``ONESHOT`` - the scheduler slices into clauses so the
      first audio can start after the first clause (SR-01/SR-12).

    Splitting is deterministic: sentence enders and commas first, then
    long clauses are wrapped on word boundaries up to ``max_clause_words``.
    Empty input yields ``()`` - callers must emit an empty-stream terminal
    event instead of synthesizing silence.
    """
    text = (text or "").strip()
    if not text:
        return ()
    if capabilities.streaming is StreamingMode.INCREMENTAL:
        return (text,)
    words_limit = max(1, int(max_clause_words))
    clauses: list[str] = []
    for raw in _CLAUSE_SPLIT.split(text):
        raw = raw.strip()
        if not raw:
            continue
        words = raw.split()
        while len(words) > words_limit:
            clauses.append(" ".join(words[:words_limit]))
            words = words[words_limit:]
        if words:
            clauses.append(" ".join(words))
    # Re-join tiny fragments so we do not synthesize one word alone - but
    # never across a sentence end (each sentence stays its own generation).
    merged: list[str] = []
    for clause in clauses:
        ends_sentence = clause.endswith((".", "!", "?", "…"))
        if (merged and len(clause.split()) < 2 and not ends_sentence
                and not merged[-1].endswith((".", "!", "?", "…"))):
            merged[-1] = f"{merged[-1]} {clause}"
        else:
            merged.append(clause)
    return tuple(merged)


@dataclass
class BackendStats:
    """Snapshot of a backend's own counters (UI/diagnostics only)."""

    engine: str = ""
    loaded: bool = False
    load_ms: int = 0
    unload_ms: int = 0
    warmup_ms: int = 0
    last_synth_ms: int = 0
    first_chunk_ms: int = 0
    audio_seconds: float = 0.0
    vram_mb: float = 0.0
    vram_allocated_mb: float = 0.0
    reference_seconds: float = 0.0
    has_reference_text: bool = False
    streaming: bool = False
    extra: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        data = {
            "engine": self.engine, "loaded": bool(self.loaded),
            "load_ms": int(self.load_ms), "unload_ms": int(self.unload_ms),
            "warmup_ms": int(self.warmup_ms),
            "last_synth_ms": int(self.last_synth_ms),
            "first_chunk_ms": int(self.first_chunk_ms),
            "audio_seconds": round(float(self.audio_seconds), 2),
            "vram_mb": round(float(self.vram_mb), 1),
            "vram_allocated_mb": round(float(self.vram_allocated_mb), 1),
            "reference_seconds": round(float(self.reference_seconds), 2),
            "reference_text": bool(self.has_reference_text),
            "streaming": bool(self.streaming),
        }
        data.update(self.extra)
        return data


@runtime_checkable
class TTSBackend(Protocol):
    """I-01: the one model-facing contract.

    Implementations live in the engine host (``auraloom_stream.backends.*``
    in a later phase; today ``tools/tts_backends.TtsBackend`` subclasses).
    The app host never imports an implementation.
    """

    backend_id: str

    def capabilities(self) -> BackendCapabilities:
        """Static capability record; may be cached by the implementation."""
        ...

    def prepare_conditioning(self, ref: ReferenceInput,
                             token=None) -> ConditioningArtifact:
        """Produce immutable conditioning for ``ref`` (may be slow)."""
        ...

    def load(self, cond: ConditioningArtifact, device: str = "cuda") -> None:
        """Load weights and apply conditioning. Idempotent per artifact."""
        ...

    def set_conditioning(self, cond: ConditioningArtifact) -> bool:
        """Swap conditioning without reloading weights (hot voice swap)."""
        ...

    def warmup(self, lang: str, token=None) -> bool:
        """Real test synthesis; True only if audio was actually produced."""
        ...

    def stream(self, text: str, lang: str, params: SynthParams,
               token) -> Iterator[AudioChunk]:
        """Yield chunks; check ``token`` at least once per chunk."""
        ...

    def synth(self, text: str, lang: str, params: SynthParams,
              token) -> np.ndarray:
        """Concatenate :meth:`stream` (default implementation is allowed)."""
        ...

    def supports(self, lang: str) -> bool:
        """Whether the backend declares the language."""
        ...

    def stats(self) -> BackendStats:
        """Numbers only - never text, audio or embeddings."""
        ...

    def unload(self) -> None:
        """Release the model and empty the CUDA cache."""
        ...


class BackendRegistry(Protocol):
    """Id -> factory map. The scheduler never imports a backend class."""

    def register(self, backend_id: str, factory: Callable[[], TTSBackend]) -> None: ...

    def create(self, backend_id: str) -> TTSBackend: ...

    def ids(self) -> list[str]: ...


class DictBackendRegistry:
    """Minimal registry used by contract tests and the first adapter phase."""

    def __init__(self) -> None:
        self._factories: dict[str, Callable[[], TTSBackend]] = {}

    def register(self, backend_id: str,
                 factory: Callable[[], TTSBackend]) -> None:
        key = str(backend_id or "")
        if not key:
            raise ValueError("backend_id is required")
        self._factories[key] = factory

    def create(self, backend_id: str) -> TTSBackend:
        try:
            factory = self._factories[str(backend_id)]
        except KeyError as exc:
            raise KeyError(f"unknown backend: {backend_id}") from exc
        return factory()

    def ids(self) -> list[str]:
        return sorted(self._factories)


__all__ = [
    "BackendCapabilities", "plan_text", "BackendStats", "TTSBackend",
    "BackendRegistry", "DictBackendRegistry",
]
