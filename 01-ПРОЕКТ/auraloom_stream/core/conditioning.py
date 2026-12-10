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
from enum import StrEnum
from typing import Any, Callable, Protocol

from .types import ReferenceInput

#: Version of the cache-key vocabulary. Bump when a key component changes
#: meaning: a stale entry from another schema must never be reused.
CACHE_KEY_SCHEMA_VERSION = "auraloom.condcache/1"


class MemoryDomain(StrEnum):
    """Which memory a byte budget actually bounds.

    A single mixed number is not a budget: CUDA reserved, CUDA allocated and
    host RAM are different resources. An implementation declares its domain
    and the number is only compared inside that domain.
    """

    HOST_RAM = "host_ram"
    CUDA_ALLOCATED = "cuda_allocated"
    CUDA_RESERVED = "cuda_reserved"
    MIXED = "mixed"


@dataclass(frozen=True)
class CacheBudget:
    """Explicit budget of a cache instance - policy, never a guarantee.

    ``max_bytes`` keeps the historical 512 MB policy value only as a
    *parameter*: it is NOT approved as a default. A deployment must set it
    from a measurement in its declared ``domain``.
    """

    max_entries: int = 4
    max_bytes: int = 512 * 1024 * 1024
    domain: MemoryDomain = MemoryDomain.HOST_RAM

    def __post_init__(self) -> None:
        if int(self.max_entries) < 1:
            raise ValueError("max_entries must be >= 1")
        if int(self.max_bytes) < 1:
            raise ValueError("max_bytes must be >= 1")
        if not isinstance(self.domain, MemoryDomain):
            raise ValueError("domain must be a MemoryDomain")


@dataclass(frozen=True)
class ConditioningKey:
    """Full identity of one conditioning artifact.

    It covers everything that can make two artifacts incompatible:

    * ``backend_id`` - two engines never share conditioning;
    * ``model_id`` / ``model_revision`` - a weights change invalidates;
    * ``schema_version`` - the artifact schema;
    * ``conditioning_artifact_id`` / ``conditioning_artifact_version`` -
      the producer's own identity;
    * ``params_digest`` - compatibility-relevant synthesis parameters;
    * the reference signature (path/size/mtime), voice profile and text
      hash - the inputs the artifact was derived from.

    The key never contains voice content, only a hash of the transcription
    and the file signature. ``repr`` hides the path; ``digest()`` is the
    only form allowed in logs or diagnostics.
    """

    backend_id: str
    reference_path: str = field(repr=False, default="")
    reference_size: int = 0
    reference_mtime_ns: int = 0
    voice_profile: str = ""
    text_hash: str = ""
    model_id: str = ""
    model_revision: str = ""
    schema_version: str = CACHE_KEY_SCHEMA_VERSION
    conditioning_artifact_id: str = ""
    conditioning_artifact_version: str = ""
    params_digest: str = ""

    def __post_init__(self) -> None:
        if not self.backend_id:
            raise ValueError("backend_id is required")
        if int(self.reference_size) < 0 or int(self.reference_mtime_ns) < 0:
            raise ValueError("reference signature must be >= 0")

    def as_tuple(self) -> tuple:
        """Stable tuple form (used as the mapping key)."""
        return (str(self.backend_id), str(self.reference_path),
                int(self.reference_size), int(self.reference_mtime_ns),
                str(self.voice_profile), str(self.text_hash),
                str(self.model_id), str(self.model_revision),
                str(self.schema_version),
                str(self.conditioning_artifact_id),
                str(self.conditioning_artifact_version),
                str(self.params_digest))

    def digest(self) -> str:
        """Short one-way digest - the only safe diagnostic form."""
        h = hashlib.blake2b(digest_size=8)
        for part in self.as_tuple():
            h.update(str(part).encode("utf-8", "replace"))
            h.update(b"\x1f")
        return h.hexdigest()

    def same_artifact_family(self, other: "ConditioningKey") -> bool:
        """Whether ``other`` may reuse this artifact (all identity equal)."""
        return self.as_tuple() == other.as_tuple()


def _text_hash(text: str | None) -> str:
    if not text:
        return ""
    return hashlib.blake2b(text.encode("utf-8", "replace"),
                          digest_size=6).hexdigest()


def cache_key(backend_id: str, ref: ReferenceInput,
              voice_profile: str | None = None, *,
              model_id: str = "", model_revision: str = "",
              schema_version: str = CACHE_KEY_SCHEMA_VERSION,
              artifact_id: str = "", artifact_version: str = "",
              params_digest: str = "") -> tuple:
    """Stable cache key for one conditioning artifact.

    Backward compatible in shape (the first six components are unchanged);
    the Wave 2 components are appended with empty defaults, so an old caller
    still gets a deterministic key. A revision or schema change always
    produces a different key - never an incompatible reuse.
    """
    abspath, size, mtime_ns = ref.signature
    key = ConditioningKey(
        backend_id=str(backend_id), reference_path=str(abspath),
        reference_size=int(size), reference_mtime_ns=int(mtime_ns),
        voice_profile=str(voice_profile or ""), text_hash=_text_hash(ref.text),
        model_id=str(model_id), model_revision=str(model_revision),
        schema_version=str(schema_version), conditioning_artifact_id=str(artifact_id),
        conditioning_artifact_version=str(artifact_version),
        params_digest=str(params_digest))
    return key.as_tuple()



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
    """LRU conditioning cache owned by the engine host.

    Thread-safety contract (Wave 2, D-CACHE-3): implementations are
    *internally locked* - every method may be called from any thread.
    ``get_or_prepare`` is single-flight per key: two callers asking for the
    same missing artifact produce it once and share the result. Eviction and
    invalidation never release an artifact while a caller still holds it
    (lease/use accounting); ``release()`` runs exactly once when the last
    user is done. ``unload()``/``invalidate()`` may run concurrently with
    ``get``; a reader either gets the old artifact (still valid) or a miss,
    never a released payload.

    Memory domain: each implementation declares ``memory_domain`` and a
    :class:`CacheBudget`; the byte number is only meaningful inside that
    domain. ``HOST_RAM`` is what an in-memory test double can measure;
    CUDA domains are UNVERIFIED without a GPU run.
    """

    memory_domain: MemoryDomain

    def budget(self) -> CacheBudget:
        """The declared budget (entries, bytes, domain)."""
        ...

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
    "artifact_bytes", "new_artifact", "CACHE_KEY_SCHEMA_VERSION",
    "ConditioningKey", "MemoryDomain", "CacheBudget",
]
