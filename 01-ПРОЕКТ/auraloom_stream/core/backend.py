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
from dataclasses import dataclass, field, fields, replace
from typing import Callable, Iterator, Protocol, runtime_checkable

import numpy as np

from .conditioning import ConditioningArtifact
from .errors import CapabilityVersionError
from .types import AudioChunk, ReferenceInput, StreamingMode, SynthParams

#: Sentence enders and clause separators used by the planner. Same intent
#: as the existing ``_split_tts_chunks`` - policy, not a model constant.
_CLAUSE_SPLIT = re.compile(r"(?<=[.!?…;:])\s+|(?<=,)\s+")

#: Version of the capability vocabulary (I-01, extended by Wave 2). This is
#: not the IPC protocol version (v3) and not ``TRANSPORT_SCHEMA_VERSION``.
#: Bump the minor part for additive fields, the major part only for a
#: semantic break that an old reader may not interpret.
CAPABILITY_SCHEMA_VERSION = "auraloom.caps/1"
#: Majors this reader understands. Anything else degrades to the safe view.
SUPPORTED_CAPABILITY_MAJORS = (1,)

#: Optional capability values. Unknown strings never become optimistic
#: behaviour: ``effective_capabilities`` maps them to the safe default.
SUSPEND_RESUME_NONE = "none"
SUSPEND_RESUME_BOUNDARY = "boundary"
SUSPEND_RESUME_MID_CLAUSE = "mid_clause"

LATENT_HANDOFF_PCM_ONLY = "pcm_only"

CONDITIONING_PER_REQUEST = "per_request"
CONDITIONING_CACHED = "cached"
CONDITIONING_SURVIVES_RELOAD = "survives_reload"

CANCEL_GRANULARITY_CHUNK = "chunk"
CANCEL_GRANULARITY_FRAME = "frame"
CANCEL_GRANULARITY_STEP = "step"

FIRST_CHUNK_IMMEDIATE = "immediate"
FIRST_CHUNK_AFTER_PREROLL = "after_preroll"

#: The conservative view of every optional capability. A backend that does
#: not declare a capability is treated exactly as if it had these values -
#: and the scheduler may never assume more.
SAFE_CAPABILITY_DEFAULTS: dict[str, object] = {
    "suspend_resume": SUSPEND_RESUME_NONE,
    "early_partial_decode": False,
    "latent_handoff": LATENT_HANDOFF_PCM_ONLY,
    "conditioning_lifecycle": CONDITIONING_PER_REQUEST,
    "cancel_granularity": CANCEL_GRANULARITY_CHUNK,
    "hold_back_ramp_ms": 0,
    "first_chunk_policy": FIRST_CHUNK_IMMEDIATE,
    "finish_flush": False,
    "metrics_marks": (),
    "hot_voice_swap": False,
}

#: Every optional capability name (used by ``has_capability``).
CAPABILITY_NAMES: tuple[str, ...] = tuple(SAFE_CAPABILITY_DEFAULTS)

#: Enum-valued optional fields and the values this reader understands.
_KNOWN_VALUES: dict[str, tuple[str, ...]] = {
    "suspend_resume": (SUSPEND_RESUME_NONE, SUSPEND_RESUME_BOUNDARY,
                       SUSPEND_RESUME_MID_CLAUSE),
    "latent_handoff": (LATENT_HANDOFF_PCM_ONLY,),
    "conditioning_lifecycle": (CONDITIONING_PER_REQUEST, CONDITIONING_CACHED,
                               CONDITIONING_SURVIVES_RELOAD),
    "cancel_granularity": (CANCEL_GRANULARITY_CHUNK, CANCEL_GRANULARITY_FRAME,
                           CANCEL_GRANULARITY_STEP),
    "first_chunk_policy": (FIRST_CHUNK_IMMEDIATE, FIRST_CHUNK_AFTER_PREROLL),
}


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
    # -- Wave 2: the I-07 vocabulary, folded into the one record ----------
    schema_version: str = CAPABILITY_SCHEMA_VERSION
    cancel_granularity: str = CANCEL_GRANULARITY_CHUNK
    finish_flush: bool = False
    metrics_marks: tuple[str, ...] = ()
    suspend_resume: str = SUSPEND_RESUME_NONE
    early_partial_decode: bool = False
    latent_handoff: str = LATENT_HANDOFF_PCM_ONLY
    conditioning_lifecycle: str = CONDITIONING_PER_REQUEST
    hold_back_ramp_ms: int = 0
    first_chunk_policy: str = FIRST_CHUNK_IMMEDIATE

    def __post_init__(self) -> None:
        if int(self.native_sample_rate) <= 0:
            raise ValueError("native_sample_rate must be > 0")
        if self.max_text_chars < 0:
            raise ValueError("max_text_chars must be >= 0")
        lo, hi = (int(self.chunk_ms_range[0]), int(self.chunk_ms_range[1]))
        if lo < 0 or hi < lo:
            raise ValueError("chunk_ms_range must be (0 <= lo <= hi)")
        if int(self.hold_back_ramp_ms) < 0:
            raise ValueError("hold_back_ramp_ms must be >= 0")
        if not str(self.schema_version or "").strip():
            raise ValueError("schema_version is required")
        if not isinstance(self.metrics_marks, tuple):
            raise ValueError("metrics_marks must be a tuple")

    def supports(self, lang: str) -> bool:
        return (lang or "").lower().strip() in self.languages

    @property
    def is_incremental(self) -> bool:
        return self.streaming is StreamingMode.INCREMENTAL

    @property
    def schema_major(self) -> int:
        """Major of ``schema_version``; ``0`` when it is not parseable."""
        try:
            tail = str(self.schema_version).rsplit("/", 1)[-1]
            return int(tail.split(".", 1)[0])
        except (TypeError, ValueError):
            return 0

    @property
    def version_supported(self) -> bool:
        return self.schema_major in SUPPORTED_CAPABILITY_MAJORS

    def value(self, name: str, default=None):
        """The raw value of one capability (never KeyError)."""
        return getattr(self, name, default)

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
            "schema_version": str(self.schema_version),
            "cancel_granularity": str(self.cancel_granularity),
            "finish_flush": bool(self.finish_flush),
            "metrics_marks": list(self.metrics_marks),
            "suspend_resume": str(self.suspend_resume),
            "early_partial_decode": bool(self.early_partial_decode),
            "latent_handoff": str(self.latent_handoff),
            "conditioning_lifecycle": str(self.conditioning_lifecycle),
            "hold_back_ramp_ms": int(self.hold_back_ramp_ms),
            "first_chunk_policy": str(self.first_chunk_policy),
        }


def effective_capabilities(caps: BackendCapabilities) -> BackendCapabilities:
    """The conservative view the scheduler is allowed to use.

    Rules (WAVE2_I01_CAPABILITIES_SPEC.md):

    * an unsupported schema major forces every optional capability to its
      safe default - the baseline fields (mode, rate, languages) stay read;
    * an unknown enum value degrades to the safe default (forward
      compatibility with a newer backend);
    * nothing is ever upgraded: an absent or unreadable capability can only
      lose features, never gain them.
    """
    values: dict[str, object] = {}
    force_safe = not caps.version_supported
    for name, safe in SAFE_CAPABILITY_DEFAULTS.items():
        raw = getattr(caps, name, safe)
        if force_safe:
            values[name] = safe
            continue
        known = _KNOWN_VALUES.get(name)
        if known is not None and str(raw) not in known:
            values[name] = safe
        else:
            values[name] = raw
    return replace(caps, **values)


def has_capability(caps: BackendCapabilities, name: str) -> bool:
    """Whether an optional capability is explicitly declared.

    A capability is declared only when its effective value differs from the
    safe default. The scheduler asks this instead of reading a raw field -
    an undeclared capability is never assumed.
    """
    if name not in SAFE_CAPABILITY_DEFAULTS:
        return False
    effective = effective_capabilities(caps)
    return getattr(effective, name) != SAFE_CAPABILITY_DEFAULTS[name]


def parse_capabilities(record: dict, *,
                       strict_version: bool = False) -> BackendCapabilities:
    """Rebuild capabilities from a mapping, ignoring unknown fields.

    Missing optional fields take their safe defaults. An unsupported major
    version returns the conservative view, or raises
    :class:`CapabilityVersionError` when ``strict_version`` is set (the
    lifecycle uses the non-strict form and stays alive).
    """
    if not isinstance(record, dict):
        raise TypeError("capabilities record must be a dict")
    names = {f.name for f in fields(BackendCapabilities)}
    known = {k: v for k, v in record.items() if k in names}
    for required in ("streaming", "native_sample_rate", "languages"):
        if required not in known:
            raise ValueError(f"capabilities record misses {required!r}")
    if not isinstance(known["streaming"], StreamingMode):
        known["streaming"] = StreamingMode(str(known["streaming"]))
    known["languages"] = tuple(known["languages"] or ())
    if "metrics_marks" in known:
        known["metrics_marks"] = tuple(known["metrics_marks"] or ())
    caps = BackendCapabilities(**known)
    if not caps.version_supported and strict_version:
        raise CapabilityVersionError(
            f"unsupported capability schema version {caps.schema_version!r}",
            details={"declared": str(caps.schema_version),
                     "supported": list(SUPPORTED_CAPABILITY_MAJORS)})
    return effective_capabilities(caps)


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
    "BackendRegistry", "DictBackendRegistry", "CAPABILITY_SCHEMA_VERSION",
    "SUPPORTED_CAPABILITY_MAJORS", "SAFE_CAPABILITY_DEFAULTS",
    "CAPABILITY_NAMES", "SUSPEND_RESUME_NONE", "SUSPEND_RESUME_BOUNDARY",
    "SUSPEND_RESUME_MID_CLAUSE", "LATENT_HANDOFF_PCM_ONLY",
    "CONDITIONING_PER_REQUEST", "CONDITIONING_CACHED",
    "CONDITIONING_SURVIVES_RELOAD", "CANCEL_GRANULARITY_CHUNK",
    "CANCEL_GRANULARITY_FRAME", "CANCEL_GRANULARITY_STEP",
    "FIRST_CHUNK_IMMEDIATE", "FIRST_CHUNK_AFTER_PREROLL",
    "effective_capabilities", "has_capability", "parse_capabilities",
]
