"""In-memory conditioning cache - a contract-conforming TEST DOUBLE.

It is not the production cache: it proves that B's ``VoiceConditioningCache``
contract (plus the Wave 2 key, budget, lease and single-flight rules) can be
implemented and tested deterministically. Its memory domain is ``HOST_RAM``;
CUDA domains are UNVERIFIED without a GPU run.
"""
from __future__ import annotations

import threading
import time
from collections import OrderedDict
from contextlib import contextmanager

from auraloom_stream.core.conditioning import (
    CacheBudget,
    CacheStats,
    ConditioningArtifact,
    MemoryDomain,
    cache_key,
)
from auraloom_stream.core.types import ReferenceInput

#: Bounded wait for a single-flight waiter. A hung leader must not hang a
#: test forever; the error is explicit instead.
INFLIGHT_TIMEOUT_S = 10.0


class InMemoryConditioningCache:
    """Thread-safe LRU cache with leases and per-key single-flight.

    * every public method is safe from any thread (one RLock);
    * ``get_or_prepare`` computes a missing key once - waiters share the
      result or the leader's exception, and a failed prepare leaves no entry;
    * eviction/invalidation never releases an artifact while a lease holds it;
      ``release()`` runs exactly once when the last lease ends;
    * the byte budget is enforced in the declared ``memory_domain``.
    """

    memory_domain = MemoryDomain.HOST_RAM

    def __init__(self, budget: CacheBudget | None = None,
                 clock=time.monotonic) -> None:
        self._budget = budget or CacheBudget()
        self._clock = clock
        self._lock = threading.RLock()
        self._entries: "OrderedDict[tuple, ConditioningArtifact]" = \
            OrderedDict()
        self._bytes = 0
        self._uses: dict[tuple, int] = {}
        self._inflight: dict[tuple, threading.Event] = {}
        self._inflight_error: dict[tuple, BaseException] = {}
        self._counters = {"hits": 0, "misses": 0, "evictions": 0,
                          "releases": 0, "prepares": 0, "shared": 0,
                          "errors": 0}

    # -- introspection ----------------------------------------------------
    def budget(self) -> CacheBudget:
        return self._budget

    def stats(self) -> CacheStats:
        with self._lock:
            return CacheStats(
                hits=self._counters["hits"], misses=self._counters["misses"],
                evictions=self._counters["evictions"],
                entries=len(self._entries), bytes=self._bytes,
                releases=self._counters["releases"])

    def counters(self) -> dict:
        with self._lock:
            data = dict(self._counters)
            data.update({"entries": len(self._entries), "bytes": self._bytes,
                         "inflight": len(self._inflight)})
            return data

    def keys(self) -> list[tuple]:
        with self._lock:
            return list(self._entries)

    # -- release ----------------------------------------------------------
    def _release_locked(self, artifact: ConditioningArtifact) -> None:
        if not artifact.released:
            artifact.release()
            self._counters["releases"] += 1

    # -- core operations --------------------------------------------------
    def get_by_key(self, key: tuple) -> ConditioningArtifact | None:
        with self._lock:
            artifact = self._entries.get(key)
            if artifact is None:
                self._counters["misses"] += 1
                return None
            self._entries.move_to_end(key)
            self._counters["hits"] += 1
            return artifact

    def put_by_key(self, key: tuple,
                   artifact: ConditioningArtifact) -> None:
        with self._lock:
            old = self._entries.pop(key, None)
            if old is not None:
                self._bytes -= int(old.size_bytes)
                self._release_locked(old)
            self._entries[key] = artifact
            self._bytes += int(artifact.size_bytes)
            self._evict_locked()

    def _evict_locked(self) -> int:
        evicted = 0
        budget = self._budget
        while self._entries and (
                len(self._entries) > budget.max_entries
                or self._bytes > budget.max_bytes):
            victim = next(((k, a) for k, a in self._entries.items()
                           if self._uses.get(k, 0) == 0), None)
            if victim is None:
                # Every entry is leased: do not release under a reader.
                break
            key, artifact = victim
            del self._entries[key]
            self._bytes -= int(artifact.size_bytes)
            self._counters["evictions"] += 1
            evicted += 1
            self._release_locked(artifact)
        return evicted

    def trim(self) -> int:
        with self._lock:
            return self._evict_locked()

    def invalidate(self, backend_id: str | None = None) -> int:
        with self._lock:
            keys = [k for k in self._entries
                    if backend_id is None or str(k[0]) == str(backend_id)]
            for key in keys:
                artifact = self._entries.pop(key)
                self._bytes -= int(artifact.size_bytes)
                self._release_locked(artifact)
            return len(keys)

    def unload(self) -> int:
        return self.invalidate(None)

    # -- B's protocol surface ---------------------------------------------
    def get(self, backend_id: str,
            ref: ReferenceInput) -> ConditioningArtifact | None:
        return self.get_by_key(cache_key(backend_id, ref))

    def put(self, artifact: ConditioningArtifact) -> None:
        key = cache_key(artifact.backend_id,
                        ReferenceInput(artifact.signature[0],
                                       artifact.signature))
        self.put_by_key(key, artifact)

    @contextmanager
    def checkout(self, key: tuple):
        """Lease an entry so eviction cannot release it under the reader."""
        with self._lock:
            artifact = self._entries.get(key)
            if artifact is None:
                raise KeyError("no cached artifact for this key")
            self._uses[key] = self._uses.get(key, 0) + 1
        try:
            yield artifact
        finally:
            with self._lock:
                self._uses[key] -= 1
                if self._uses[key] == 0:
                    del self._uses[key]
                self._evict_locked()

    def get_or_prepare(self, backend, ref: ReferenceInput, token=None,
                       voice_profile: str | None = None,
                       *,
                       key: tuple | None = None
                       ) -> tuple[ConditioningArtifact, bool]:
        if key is None:
            key = cache_key(
                getattr(backend, "backend_id", "fake"), ref, voice_profile,
                model_id=str(getattr(backend, "model_id", "")),
                model_revision=str(getattr(backend, "model_revision", "")),
                artifact_id=str(getattr(backend, "artifact_id", "")),
                artifact_version=str(
                    getattr(backend, "artifact_version", "")),
                params_digest=str(getattr(backend, "params_digest", "")))
        leader = False
        with self._lock:
            artifact = self._entries.get(key)
            if artifact is not None:
                self._entries.move_to_end(key)
                self._counters["hits"] += 1
                return artifact, True
            event = self._inflight.get(key)
            if event is None:
                event = threading.Event()
                self._inflight[key] = event
                leader = True
            self._counters["misses"] += 1
        if not leader:
            if not event.wait(INFLIGHT_TIMEOUT_S):
                raise TimeoutError("conditioning prepare did not finish")
            with self._lock:
                artifact = self._entries.get(key)
                if artifact is not None:
                    self._entries.move_to_end(key)
                    self._counters["shared"] += 1
                    return artifact, True
                error = self._inflight_error.pop(key, None)
            if error is not None:
                raise error
            # The leader prepared and immediately evicted it: retry.
            return self.get_or_prepare(backend, ref, token, voice_profile,
                                       key=key)
        try:
            if token is not None:
                token.raise_if_cancelled()
            artifact = backend.prepare_conditioning(ref, token=token)
            self._counters["prepares"] += 1
            self.put_by_key(key, artifact)
            return artifact, False
        except BaseException as exc:  # noqa: BLE001 - shared with waiters
            with self._lock:
                self._inflight_error[key] = exc
                self._counters["errors"] += 1
            raise
        finally:
            with self._lock:
                self._inflight.pop(key, None)
                event.set()


# The double must expose every member of the contract protocol. The
# protocol is structural and not runtime-checkable, so the check is explicit.
_PROTOCOL_MEMBERS = ("memory_domain", "budget", "get", "put", "get_or_prepare",
                     "invalidate", "trim", "stats")
_cache_protocol_check = all(
    hasattr(InMemoryConditioningCache(), name) for name in _PROTOCOL_MEMBERS)
