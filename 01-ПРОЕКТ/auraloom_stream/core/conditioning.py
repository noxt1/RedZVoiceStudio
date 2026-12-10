"""M-03 ``core.conditioning`` - VoiceConditioningCache contracts.

Contract: ``Documentation/REPORTS/STREAMING_ENGINE_CONTRACTS.md`` §M-03.

Absorbs the conditioning primitives that today live inside each backend
(``XTTS.gpt_latent/spk_emb``, ``Qwen._prompt``, ``Zonos._emb``) and the
invalidation primitive ``tts_backends._ref_sig`` / ``prepare_reference``.
The cache is the *owner* of cross-request conditioning; the backend stays
the producer (``wrap`` in the absorption table).

Invariants (CR-01..CR-09):

* Key: ``(backend_id, abspath, size, mtime_ns, voice_profile, text_hash)``.
  Same path with new bytes is a miss; the reference file is never touched.
* Artifacts are immutable and shareable between outgoing and incoming
  requests when the voice is the same; a per-direction voice adds a key
  component instead of mutating the artifact.
* LRU bounded both by entries (default 4) and bytes (default 512 MB); the
  byte budget counts GPU tensors, so eviction must call ``release()`` under
  the model gate.
* Invalidation on reference change, model unload and model switch.
* Nothing user-audible is cached here: only derived conditioning. The
  reference file remains the source of truth on disk (CR-09).
"""

from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Protocol

from .types import ReferenceInput


def _text_hash(text: str | None) -> str:
    if not text:
        return ""
    return hashlib.blake2b(text.encode("utf-8", "replace"),
                          digest_size=6).hexdigest()


def cache_key(backend_id: str, ref: ReferenceInput,
              voice_profile: str | None = None) -> tuple:
    """Stable cache key for one conditioning artifact.

    ``signature`` is ``(abspath, size, mtime_ns)``; ``text_hash`` covers
    Qwen's exact-clone mode where the reference transcription changes the
    prompt. The key never contains the file contents.
    """
    abspath, size, mtime_ns = ref.signature
    return (str(backend_id), str(abspath), int(size), int(mtime_ns),
            str(voice_profile or ""), _text_hash(ref.text))


@dataclass(frozen=True)
class ConditioningArtifact:
    """Immutable, backend-opaque conditioning payload.

    ``payload`` is model-specific and may hold CUDA tensors. ``release_fn``
    (optional) frees them; ``release()`` is idempotent and is called exactly
    once by cache eviction, unload or switch. The artifact is never mutated
    by ``stream()`` (CR-02).
    """

    backend_id: str
    signature: tuple[str, int, int]
    payload: Any = field(repr=False, compare=False, default=None)
    reference_seconds: float = 0.0
    size_bytes: int = 0
    created_ts: float = 0.0
    release_fn: Callable[[], None] | None = field(
        default=None, repr=False, compare=False)
    _released: bool = field(default=False, init=False, repr=False,
                            compare=False)

    def __post_init__(self) -> None:
        if not self.backend_id:
            raise ValueError("ConditioningArtifact.backend_id is required")
        if self.size_bytes < 0:
            raise ValueError("size_bytes must be >= 0")

    @property
    def released(self) -> bool:
        return self._released

    def release(self) -> None:
        """Free payload resources exactly once (idempotent)."""
        if self._released:
            return
        object.__setattr__(self, "_released", True)
        if self.release_fn is not None:
            try:
                self.release_fn()
            finally:
                object.__setattr__(self, "payload", None)

    def matches(self, backend_id: str, ref: ReferenceInput) -> bool:
        return (self.backend_id == backend_id
                and self.signature == ref.signature)


@dataclass(frozen=True)
class CacheStats:
    """Counters required by CR-08 - numbers only."""

    hits: int = 0
    misses: int = 0
    evictions: int = 0
    entries: int = 0
    bytes: int = 0
    releases: int = 0

    @property
    def hit_rate(self) -> float:
        total = self.hits + self.misses
        return (self.hits / total) if total else 0.0

    def as_dict(self) -> dict:
        return {"hits": self.hits, "misses": self.misses,
                "evictions": self.evictions, "entries": self.entries,
                "bytes": self.bytes, "releases": self.releases,
                "hit_rate": round(self.hit_rate, 4)}


class VoiceConditioningCache(Protocol):
    """LRU conditioning cache owned by the engine host."""

    def get(self, backend_id: str,
            ref: ReferenceInput) -> ConditioningArtifact | None:
        """Return a cached artifact or None (a hit updates LRU order)."""
        ...

    def put(self, artifact: ConditioningArtifact) -> None:
        """Insert; evicts LRU entries (calling ``release``) when over budget."""
        ...

    def get_or_prepare(self, backend, ref: ReferenceInput,
                       token=None,
                       voice_profile: str | None = None
                       ) -> tuple[ConditioningArtifact, bool]:
        """Return ``(artifact, hit)``; prepares on miss (cancellable)."""
        ...

    def invalidate(self, backend_id: str | None = None) -> int:
        """Drop (and release) entries; ``None`` clears all. Returns count."""
        ...

    def trim(self) -> int:
        """Enforce entry/byte budgets; returns evicted count."""
        ...

    def stats(self) -> CacheStats:
        ...


#: Default budgets (CR-01/MR-08). A cached artifact is not an optimization
#: detail: measured 1.37 s first computation vs 0.03 s cached.
DEFAULT_MAX_ENTRIES = 4
DEFAULT_MAX_BYTES = 512 * 1024 * 1024


def artifact_bytes(payload: Any) -> int:
    """Best-effort payload size in bytes for the cache budget.

    Understands numpy arrays and torch tensors without importing torch
    (``element_size``/``nelement`` are duck-typed); anything else is 0 and
    must report ``size_bytes`` itself.
    """
    try:
        if hasattr(payload, "nbytes"):
            return int(payload.nbytes)
        if hasattr(payload, "element_size") and hasattr(payload, "nelement"):
            return int(payload.element_size()) * int(payload.nelement())
        if isinstance(payload, (tuple, list)):
            return sum(artifact_bytes(item) for item in payload)
        if isinstance(payload, dict):
            return sum(artifact_bytes(v) for v in payload.values())
    except Exception:
        return 0
    return 0


def new_artifact(backend_id: str, ref: ReferenceInput, payload: Any,
                 reference_seconds: float = 0.0,
                 release_fn: Callable[[], None] | None = None,
                 size_bytes: int | None = None) -> ConditioningArtifact:
    """Build an artifact with a computed size and a creation timestamp."""
    return ConditioningArtifact(
        backend_id=str(backend_id), signature=ref.signature, payload=payload,
        reference_seconds=float(reference_seconds),
        size_bytes=(artifact_bytes(payload) if size_bytes is None
                    else int(size_bytes)),
        created_ts=time.monotonic(), release_fn=release_fn)


__all__ = [
    "cache_key", "ConditioningArtifact", "CacheStats",
    "VoiceConditioningCache", "DEFAULT_MAX_ENTRIES", "DEFAULT_MAX_BYTES",
    "artifact_bytes", "new_artifact",
]
