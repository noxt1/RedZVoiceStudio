# WAVE2_CONDITIONING_CACHE_SPEC

Contract for the voice-conditioning cache. **No production cache exists yet.**
This document defines a verifiable contract and the tests of an in-memory
contract double; it does not claim a production cache is ready.

| Field | Value |
|---|---|
| Document | `REPORTS/WAVE2_CONDITIONING_CACHE_SPEC.md` |
| Worktree | `B:\Auraloom-Wave1\wave2` |
| Branch | `fix/wave2-contract-alignment-2026-12-10` |
| Contract source | B `core/conditioning.py` (`484ce90`), extended additively |
| Double | `tests/fakes/conditioning_cache.py` (`InMemoryConditioningCache`) |
| Tests | `tests/streaming/test_conditioning_cache_contract.py` (19) |
| Status | Contract + test double; production implementation NOT delivered |

Honesty statement: the byte budget was measured only in host RAM. CUDA
allocated/reserved memory was **not** measured (no GPU run in this wave) and
stays `UNVERIFIED`.

---

## 1. Key identity

`ConditioningKey` (frozen) - every component that can make two artifacts
incompatible:

| Component | Why it is in the key |
|---|---|
| `backend_id` | two engines never share conditioning |
| `model_id` | different model, different artifact |
| `model_revision` | a weights revision invalidates |
| `schema_version` | `auraloom.condcache/1`; a schema change invalidates |
| `conditioning_artifact_id` | producer identity |
| `conditioning_artifact_version` | producer version |
| `params_digest` | compatibility-relevant synthesis parameters |
| reference `(abspath, size, mtime_ns)` | the input file identity |
| `voice_profile` | per-direction/per-profile voice |
| `text_hash` | exact-clone modes where the transcription changes the prompt |

Rules:

- a revision or schema change **must never** reuse an incompatible artifact;
- the key contains no voice content, only a hash of the transcription;
- `repr(key)` hides the path; `key.digest()` (blake2b/8) is the only form
  allowed in logs or diagnostics;
- `cache_key()` keeps its old positional shape and appends the new components,
  so old callers still get a deterministic key.

## 2. Thread safety

Implementations are **internally locked**; every method is callable from any
thread.

| Situation | Required behaviour | Test |
|---|---|---|
| Concurrent read | no corruption; identical artifact seen | `test_concurrent_reads_are_safe` |
| Concurrent load of one key | computed **once**, all callers share it | `test_parallel_load_single_flight` |
| Duplicate compute prevention | single-flight per key; waiters get the leader's result or error | same |
| Eviction vs use | never release while leased; release once when the last lease ends | `test_eviction_respects_lease_then_releases_once` |
| Unload | drops (and releases) everything | `test_unload_and_reload` |
| Reload | a later request recomputes; no stale artifact | same |
| Load error | no half entry, in-flight cleaned, next call retries | `test_restore_error_leaves_no_half_entry` |
| Resource release | exactly once on evict/invalidate; idempotent artifact release | `test_resource_release_is_exactly_once` |
| Privacy | stats carry numbers only, never keys/payloads | `test_no_user_data_in_stats` |

A `checkout(key)` lease is the additive safe-read API: the artifact cannot be
released under the reader. The production cache must provide an equivalent.

## 3. Memory domain and budget

`MemoryDomain` is explicit: `host_ram`, `cuda_allocated`, `cuda_reserved`,
`mixed`. The byte number is only comparable inside one domain.

**512 MB is NOT approved.** `CacheBudget(max_entries, max_bytes, domain)` is a
policy parameter. The budget must be derived from a measurement per backend:

- measured artifact bytes (payload + descriptor) per backend;
- how many entries may really be live at once (default 4 is a policy, not a
  measured requirement);
- the domain of the number.

Proposed eviction policy: **LRU by entries and bytes inside the declared
domain**, one cache keyed by `backend_id`, invalidated on backend switch (only
one backend is loaded at a time), with a global cap stated per domain if more
than one backend ever shares it. There is no TTL; lifetime ends at
invalidate/unload/switch/explicit trim. No arbitrary limit: a limit is set
from the measured table below.

### Measurements on this stand (host RAM only)

| Measurement | Value | Method |
|---|---|---|
| `artifact_bytes` of a 1 MiB `float32` numpy payload | `1 048 576` | `artifact_bytes()` |
| tracemalloc heap delta for that artifact + cache entry | within `[1 MiB, 4 MiB)` | `tracemalloc` test |
| put+get of a 1 MiB artifact | ~`0.92 us/op` | 1000 iterations, `time.perf_counter` |
| cache hit on the Fake artifact (96 B) | ~`0.38 us` | 2000 iterations |
| `InMemoryConditioningCache` artifact (Fake) | `96 B` | `stats().bytes` |
| Domain of the double | `host_ram` | declared |

Not measured: CUDA allocated/reserved bytes, GPU-side release cost, real
backend artifact sizes (the Fake payload is 96 B; a real backend is not
available here). Those stay `UNVERIFIED`.

## 4. Production requirements (not yet implemented)

1. A real `VoiceConditioningCache` implementation with leases and
   single-flight.
2. A measurement of each real backend's artifact size and domain before any
   budget is chosen.
3. A U-06 probe (does an artifact survive a reload?) before advertising
   `survives_reload`.
4. Log redaction: never print a raw key (it contains the reference path).

The test double is evidence that the contract is implementable and testable,
not that the production cache exists.
